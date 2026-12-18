"""Acceptance must distinguish transport errors, wrong people and abstentions."""

from unittest import TestCase

from scripts.kin_terms_acceptance import judge, summarize


def _row(reply: str) -> dict:
    ok, _, mentioned, hit = judge(reply, "mom")
    return {"ok": ok, "mentioned": mentioned, "preferred_hit": hit}


class KinTermsAcceptanceTest(TestCase):
    def test_wrong_person_and_mixed_address_are_not_hits(self):
        self.assertFalse(_row("老爷子睡得好吗？")["ok"])
        self.assertFalse(_row("叔叔还好吗？")["ok"])
        self.assertFalse(_row("老妈，阿姨还好吗？")["preferred_hit"])
        self.assertFalse(_row("她还好吗？")["mentioned"])
        self.assertTrue(_row("你妈妈还好吗？")["mentioned"])

    def test_acceptance_requires_real_responses_and_enough_names(self):
        named = [_row("老妈今天怎么样？")] * 10
        pronouns = [_row("她呢？")] * 10
        self.assertTrue(summarize(named + pronouns)["accepted"])
        self.assertFalse(summarize(named + pronouns[:-1])["accepted"])
        self.assertFalse(summarize(pronouns * 2)["accepted"])
        self.assertFalse(summarize([_row("你妈呢？")] * 20)["accepted"])
        result = summarize(named + pronouns + [{"ok": False, "request_error": True}, _row("阿姨呢？")])
        self.assertEqual(result["wrong"], 1)
        self.assertEqual(result["request_errors"], 1)
        self.assertFalse(result["accepted"])
