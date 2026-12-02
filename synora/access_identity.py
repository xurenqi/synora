"""Optional Cloudflare Access authentication. No unverified identity headers."""
import json
import re
from pathlib import Path

class AccessIdentity:
    def __init__(self,chat,config,*,key_client=None):
        if not isinstance(config,dict) or set(config)!={"issuer","audience","members"}:
            raise ValueError("invalid Access configuration")
        issuer=config["issuer"]
        if not isinstance(issuer,str) or not re.fullmatch(r"https://[a-z0-9-]+\.cloudflareaccess\.com",issuer):
            raise ValueError("invalid Access issuer")
        audience=config["audience"]
        if not isinstance(audience,str) or not re.fullmatch(r"[a-f0-9]{64}",audience):
            raise ValueError("invalid Access audience")
        members=config["members"]
        if not isinstance(members,dict) or not members:
            raise ValueError("explicit identity mapping required")
        self.chat,self.issuer,self.audience=chat,issuer,audience
        self.members={}
        with chat.store.transaction(write=False) as db:
            for email,member in members.items():
                if not isinstance(email,str) or "@" not in email or not isinstance(member,str):
                    raise ValueError("invalid identity mapping")
                row=db.execute("SELECT kind FROM chat_members WHERE id=?",(member,)).fetchone()
                if row is None or row["kind"]!="human" or email.casefold() in self.members:
                    raise ValueError("mapping requires an existing human member")
                self.members[email.casefold()]=member
        import jwt
        self.jwt=jwt
        self.keys=key_client if key_client is not None else jwt.PyJWKClient(issuer+"/cdn-cgi/access/certs",cache_jwk_set=True,lifespan=300,timeout=5)

    @classmethod
    def from_file(cls,chat,path):
        return cls(chat,json.loads(Path(path).read_text(encoding="utf-8")))

    def authenticate(self,headers):
        values=headers.get_all("Cf-Access-Jwt-Assertion") or []
        if len(values)!=1 or not 32<=len(values[0])<=16384:
            raise PermissionError("Access authentication required")
        token=values[0]
        try:
            # Never use an incoming token to choose issuer, audience or key URL.
            header=self.jwt.get_unverified_header(token)
            if header.get("alg")!="RS256" or not isinstance(header.get("kid"),str) or not header["kid"]:
                raise ValueError("invalid signing header")
            key=self.keys.get_signing_key_from_jwt(token).key
            claims=self.jwt.decode(token,key,algorithms=["RS256"],audience=self.audience,issuer=self.issuer,
                                  options={"require":["exp","iat","iss","aud","sub","email"]})
            email=claims["email"]
            if claims.get("type")!="app" or not isinstance(email,str) or not isinstance(claims["sub"],str) or not claims["sub"]:
                raise ValueError("human application token required")
            member=self.members.get(email.casefold())
            if member is None:
                raise ValueError("identity not mapped")
        except Exception:
            # Key fetch and validation failures deny access; never log JWT or claims.
            raise PermissionError("Access authentication failed") from None
        with self.chat.store.transaction(write=False) as db:
            row=db.execute("SELECT id,name,kind FROM chat_members WHERE id=? AND kind='human'",(member,)).fetchone()
            if row is None:
                raise PermissionError("identity not available")
            return dict(row)
