"""Synthetic startup binding; no service launch or real provider calls."""
import unittest
from pathlib import Path
from unittest.mock import patch
import test_structured_runtime as fixture
from synora.structured_startup import StructuredHost
from synora.chat_live import LiveChat
from synora.chat_worker import configure
from synora.chat_activation import Activation,CONSUMER
from synora.events import EventConsumer
from synora.store import Conflict

class StructuredStartupTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.StructuredRuntimeTests.open
    build=fixture.StructuredRuntimeTests.build
    send=fixture.StructuredRuntimeTests.send
    claim=fixture.StructuredRuntimeTests.claim
    proposal=fixture.StructuredRuntimeTests.proposal
    select=fixture.StructuredRuntimeTests.select
    capture=fixture.StructuredRuntimeTests.capture
    admit=fixture.StructuredRuntimeTests.admit
    counts=fixture.StructuredRuntimeTests.counts
    task=fixture.StructuredRuntimeTests.task
    reopen=fixture.StructuredRuntimeTests.reopen
    owner=fixture.StructuredRuntimeTests.owner
    configured=fixture.StructuredRuntimeTests.configured
    _cutover_fixture=fixture.StructuredRuntimeTests._cutover_fixture

    def setUp(self):
        fixture.StructuredRuntimeTests.setUp(self)
        self.gwroot=self.root/"gateway";self.gwroot.mkdir(mode=0o700)
        self.config={"providers":{"shared":{"kind":"shared","socket":str(self.gwroot/"provider.sock"),
                        "model":"deepseek-flash","max_tokens":512}},
                    "bindings":{self.ai:"shared"},
                    "cognition":{"root":str(self.root/"private"),"rooms":{}}}
        self.path=Path("/etc/synora/structured.json")

    def policy_for(self,boundary):
        return {"identity":self.ai,"intake":{**self.policy,"after_chat_event":boundary},
                "prompt_variant":"v1","reply_grant":"/run/synora/synora-structured-reply.enabled",
                "review_grant":"/run/synora/synora-cognition-review.enabled",
                "native_release":"/etc/synora/independent-native.json"}

    async def test_requires_staged_migration(self):
        setup,_=self.configured()
        Activation(self.chat.store).initialize(EventConsumer(self.chat.store,CONSUMER),self.config)
        live=LiveChat(self.chat.store,self.config,"/run/synora/fixture.enabled")
        with patch("synora.structured_startup.read_source_policy",return_value=self.policy_for(0)):
            with self.assertRaises(Conflict):
                StructuredHost(self.chat,self.config,live,setup,self.path)

    async def test_shared_configuration_and_separate_grants(self):
        plan,_=await self._cutover_fixture(host_config=self.config)
        policy=self.policy_for(plan["chat_boundary"])
        setup,owner=self.configured()
        live=LiveChat(self.chat.store,self.config,"/run/synora/fixture.enabled")
        granted={policy["reply_grant"],str(live.grant)}
        with patch("synora.structured_startup.read_source_policy",return_value=policy.copy()) as read,patch(
                "synora.structured_startup.grant_active",side_effect=lambda p:str(p) in granted):
            host=StructuredHost(self.chat,self.config,live,setup,self.path)
            web=StructuredHost(self.chat,self.config,live,setup,self.path)
            self.assertEqual(host.choices.policy_hash,web.choices.policy_hash)
            self.assertEqual(host.queue.policy_hash,web.queue.policy_hash)
            self.assertFalse(host.reply_authorize(owner,plan["chat_boundary"]))
            fresh=plan["chat_boundary"]+1
            self.assertTrue(host.reply_authorize(owner,fresh))
            self.assertFalse(web.review.allowed(owner))
            granted.add(policy["review_grant"])
            self.assertTrue(web.review.allowed(owner))
            granted.remove(policy["reply_grant"])
            self.assertFalse(host.reply_authorize(owner,fresh))
            self.assertTrue(web.review.allowed(owner))
            read.return_value={**policy,"prompt_variant":"scope-v2"}
            self.assertFalse(web.review.allowed(owner))
            read.return_value=policy.copy()
            release_policy={"owner":self.human,"room":self.room,"identity":self.ai,
                "target":self.target,"policy_hash":host.queue.policy_hash,
                "after_chat_event":plan["chat_boundary"],"expires":2**31,
                "grant":"/run/synora/synora-independent-native.enabled"}
            router=configure(self.chat,self.config,allow_network=True,live=live)
            with patch("synora.independent_native_release.read_source_policy",return_value=release_policy),patch(
                    "synora.independent_native_release.grant_active",return_value=False):
                release=host.bind_worker(router)
                self.assertIs(router.structured_queue,host.queue)
                self.assertEqual(live.source_policy,web.choices.policy_hash)
                self.assertFalse(release.allowed(owner,fresh))
            self.assertEqual(self.cap.get(self.target)["revision"],1)
