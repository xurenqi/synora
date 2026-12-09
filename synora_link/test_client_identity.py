"""Transport compatibility regression: identify the application, not a browser."""
import threading
import unittest
from wsgiref.simple_server import make_server
from synora_link.recipient import JSONClient, APIError

class ClientIdentityTests(unittest.TestCase):
    def test_identified_client_and_auth_denial(self):
        observed=[]
        def app(env,start):
            observed.append((env["HTTP_USER_AGENT"],env.get("HTTP_AUTHORIZATION")))
            start("401 Unauthorized",[("Content-Type","application/json")])
            return [b'{"error":"authentication required"}']
        with make_server("127.0.0.1",0,app) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                client=JSONClient("http://127.0.0.1:"+str(server.server_port),loopback=True)
                with self.assertRaises(APIError) as exc:
                    client.call("/api/sessions")
                self.assertEqual(exc.exception.status,401)
                self.assertEqual(observed,[("Synora-Link/1.0 (+https://link.clemio.top)",None)])
            finally:
                server.shutdown();thread.join(3)
if __name__=="__main__":unittest.main()
