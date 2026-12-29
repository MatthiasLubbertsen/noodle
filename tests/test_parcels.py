"""parcel tracking (bot/parcels.py, tools._parcels). payloads are made up, in the carriers' real shape."""
import datetime
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import config
from bot import parcels, tools
from bot.tz import AMSTERDAM_TZ

DM = {"is_dm": True, "channel": "D1"}
NOW = datetime.datetime.now(AMSTERDAM_TZ)
TOMORROW = (NOW + datetime.timedelta(days=1)).replace(hour=13, minute=0, second=0, microsecond=0)
CODE = "3SABCD1234567"
BOL = "https://link.bol.com/t/mailtoken?notificationId=1&x=2"


def snap(status, start=None, end=None, text="", sender=""):
    return parcels._snap(status, text, start and start.isoformat(), end and end.isoformat(), sender)


def scan(code, hour):
    return {"observationDate": f"2026-05-22T{hour:02d}:00:00+02:00", "observationCode": code}


def http_error(code, location=None):
    headers = email.message.Message()
    if location:
        headers["Location"] = location
    return urllib.error.HTTPError("https://x", code, "x", headers, io.BytesIO(b""))


class State(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for name, value in (("DATA_DIR", Path(d.name)), ("PARCELS_PATH", Path(d.name) / "parcels.json"),
                            ("PARCEL_POSTCODE", "")):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)

    def carriers(self, **answers):
        """fake carriers: a snapshot, an exception, or a list of those"""
        for name, answer in answers.items():
            p = mock.patch.object(parcels, f"_{name}", **(
                {"side_effect": answer} if isinstance(answer, (list, Exception)) else {"return_value": answer}))
            p.start()
            self.addCleanup(p.stop)

    def spy(self, seen):
        """a fake postnl that remembers what it was asked"""
        p = mock.patch.object(parcels, "_postnl", side_effect=lambda q: seen.append(dict(q)) or snap("in_transit"))
        p.start()
        self.addCleanup(p.stop)

    def age(self, days):
        items = parcels._load()
        items[0]["changed"] = (NOW - datetime.timedelta(days=days)).isoformat()
        parcels._save(items)


class Links(unittest.TestCase):
    def check(self, url, carrier, code="", postcode=""):
        got = parcels.find_link(f"look <{url}|here>")
        self.assertEqual((got["carrier"], got["code"], got["postcode"]), (carrier, code, postcode))

    def test_links(self):
        self.check(f"https://jouw.postnl.nl/track-and-trace/{CODE}-NL-1234AB", "postnl", CODE, "1234AB")
        self.check(f"https://jouw.postnl.nl/track-and-trace/{CODE}-NL-1234AB?language=nl", "postnl", CODE, "1234AB")
        self.check(f"https://jouw.postnl.nl/#!/track-en-trace/{CODE}/NL/1234AB", "postnl", CODE, "1234AB")
        self.check("https://my.dhlecommerce.nl/home/tracktrace/JVGL0123456789/1234AB", "dhl", "JVGL0123456789", "1234AB")
        self.check("https://www.dhlparcel.nl/nl/volg-uw-zending-0?tt=JVGL0123456789&amp;pc=1234AB", "dhl", "JVGL0123456789", "1234AB")
        self.check(BOL.replace("&", "&amp;"), "ampere")

    def test_ampere_link_is_unescaped(self):
        self.assertEqual(parcels.find_link(BOL.replace("&", "&amp;"))["link"], BOL)

    def test_other_links(self):
        for url in ("https://www.bol.com/nl/p/lamp/123", "https://evilpostnl.nl/track-and-trace/" + CODE,
                    "https://postnl.nl.evil.com/track-and-trace/" + CODE, "https://jouw.postnl.nl/"):
            self.assertIsNone(parcels.find_link(url), url)


class PostNL(unittest.TestCase):
    def test_status_follows_the_newest_scan_and_skips_admin_codes(self):
        colli = {"statusPhase": {"message": "Bezorger is onderweg"}, "sender": {"names": {"companyName": "Shop"}},
                 "routeInformation": {"plannedDeliveryTimeWindow": {
                     "startDateTime": "2026-05-22T13:00:00+02:00", "endDateTime": "2026-05-22T15:00:00+02:00"}},
                 "analyticsInfo": {"allObservations": [scan("J05", 9), scan("A19", 10), scan("J01", 3)]}}
        got = parcels.read_postnl(colli)
        self.assertEqual((got["status"], got["sender"]), ("out_for_delivery", "Shop"))
        self.assertIn("T13:00", got["from"])

    def test_words_when_there_are_no_codes(self):
        for message, status in (("Pakket is nog niet door PostNL ontvangen of verwerkt", "registered"),
                                ("Pakket ligt klaar bij PostNL-punt", "pickup"), ("Pakket is bezorgd", "delivered"),
                                ("Iets heel nieuws", "unknown")):
            self.assertEqual(parcels.read_postnl({"statusPhase": {"message": message}})["status"], status)

    def test_nulls_everywhere(self):
        self.assertEqual(parcels.read_postnl({"statusPhase": None, "eta": None, "routeInformation": None})["status"], "unknown")

    def test_empty_colli_is_not_found(self):
        with mock.patch.object(parcels, "get_json", return_value={"colli": {}}) as get:
            got = parcels._postnl({"code": CODE, "country": "NL", "postcode": "1234AB"})
        self.assertEqual(got["status"], "not_found")
        self.assertTrue(get.call_args[0][0].endswith(f"/{CODE}-NL-1234AB"))


class DHL(unittest.TestCase):
    def read(self, *events, **extra):
        return parcels.read_dhl({"events": [dict(zip(("category", "status"), e)) for e in events], **extra})

    def test_statuses(self):
        start = ("DATA_RECEIVED", "PRENOTIFICATION_RECEIVED")
        for event, status in ((("IN_DELIVERY", "OUT_FOR_DELIVERY"), "out_for_delivery"),
                              (("DELIVERED", "DELIVERED_AT_PARCELSTATION"), "pickup"),
                              (("DELIVERED", "DELIVERED_IN_MAILBOX"), "delivered"),
                              (("UNDERWAY", "PARCEL_READY_FOR_RETURN_TO_HUB"), "in_transit"),
                              (("PROBLEM", "REFUSED_BY_RECEIVER"), "returning"),
                              (("LEG", "LEG_CREATED"), "registered"),
                              (("INTERVENTION", "INTERVENTION_RECEIVER_REQUESTS_DELIVERY_AT_NEIGHBOURS"), "in_transit"),
                              (("PROBLEM", "MISSORT"), "problem")):
            self.assertEqual(self.read(start, event)["status"], status, event)

    def test_window(self):
        got = self.read(("UNDERWAY", "X"), plannedDeliveryTimeframe="2026-05-22T13:00:00+02:00/2026-05-22T15:00:00+02:00")
        self.assertIn("T15:00", got["to"])

    def test_wrong_postcode_falls_back_and_404_is_not_found(self):
        ok = [{"barcode": CODE, "events": [{"category": "UNDERWAY"}]}]
        p = {"code": CODE, "postcode": "1234AB"}
        with mock.patch.object(parcels, "get_json", side_effect=[http_error(404), ok]):
            self.assertEqual(parcels._dhl(p)["status"], "in_transit")
        with mock.patch.object(parcels, "get_json", side_effect=[http_error(404), http_error(404)]):
            self.assertEqual(parcels._dhl(p)["status"], "not_found")
        with mock.patch.object(parcels, "get_json", side_effect=http_error(500)):
            self.assertRaises(urllib.error.HTTPError, parcels._dhl, p)


def page(*statuses, extra=""):
    rows = "".join(f'<div data-test-id="history-entry-0"><span data-test-id="history-entry-status">{s}</span></div>' for s in statuses)
    return f'<html>{rows}<span data-test-id="company-name-value">bol</span>{extra}</html>'


class Ampere(unittest.TestCase):
    HOPS = [http_error(302, "https://bol.prd.amperebezorgt.nl/nl/key/k"), http_error(307, "/nl/parcel/tok%3D")]

    def open(self, *answers):
        self.urls = []
        answers = list(answers)

        def fake(req, timeout=None):
            self.urls.append(req.full_url)
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return io.BytesIO(a.encode())

        opener = mock.Mock(open=fake)
        with mock.patch.object(parcels.urllib.request, "build_opener", return_value=opener):
            return parcels.fetch(self.p)

    def setUp(self):
        self.p = {"carrier": "ampere", "code": "", "postcode": "", "link": BOL}

    def test_follows_the_link_and_reads_the_page(self):
        window = json.dumps({"data": {"deliveryWindow": {"from": "2026-08-12T17:40:00.000Z", "to": "2026-08-12T20:00:00.000Z"}}})
        got = self.open(*self.HOPS, page("Bezorger is onderweg", "Pakket is gesorteerd"), window)
        self.assertEqual((got["status"], got["sender"]), ("out_for_delivery", "bol"))
        self.assertIn("T19:40", got["from"])
        self.assertTrue(self.urls[-1].endswith("sid=tok%3D"))

    def test_no_window_is_fine(self):
        got = self.open(*self.HOPS, page("Pakket is aangemeld maar nog niet ontvangen door Ampère"), http_error(500))
        self.assertEqual((got["status"], got["from"]), ("registered", None))

    def test_new_sentence_is_unknown_with_its_text(self):
        got = self.open(*self.HOPS, page("Iets nieuws", "Pakket is gesorteerd"), "{}")
        self.assertEqual((got["status"], got["text"]), ("unknown", "Iets nieuws"))

    def test_error_page_and_changed_page(self):
        with self.assertRaises(parcels.DeadLink):
            self.open(*self.HOPS, page(extra='<h1 data-test-id="error-title">Open de link opnieuw</h1>'))
        with self.assertRaises(ValueError):  # not a dead link: he'd be told to get a new one for nothing
            self.open(*self.HOPS, page(), "{}")

    def test_never_leaves_bol_and_ampere(self):
        for target in ("https://evil.com/nl/parcel/x", "http://bol.com/x", "https://bol.com:8443/x", "https://169.254.169.254/"):
            with self.assertRaises(parcels.DeadLink):
                self.open(http_error(302, target))
            self.assertEqual(len(self.urls), 1, target)

    def test_bol_link_to_postnl(self):
        with mock.patch.object(parcels, "_postnl", return_value=snap("in_transit")):
            got = self.open(http_error(302, f"https://jouw.postnl.nl/track-and-trace/{CODE}-NL-1234AB"))
        self.assertEqual((got["status"], self.p["carrier"], self.p["code"]), ("in_transit", "postnl", CODE))


class Track(State):
    def test_code_without_carrier_asks_both(self):
        self.carriers(postnl=snap("not_found"), dhl=snap("in_transit"))
        out = parcels.track({"code": CODE, "name": "keyboard"})
        self.assertIn("saved", out)
        self.assertIn("keyboard (dhl)", out)

    def test_code_nobody_knows(self):
        self.carriers(postnl=snap("not_found"), dhl=snap("not_found"))
        self.assertIn("not saved", parcels.track({"code": CODE}))
        self.assertEqual(parcels._load(), [])
        out = parcels.track({"code": CODE, "carrier": "postnl"})  # he says it's real: wait for it
        self.assertIn("saved", out)
        self.assertIn("postcode", out)

    def test_postcode_and_link_stay_private(self):
        self.carriers(postnl=snap("in_transit"), ampere=snap("in_transit"))
        out = parcels.track({"code": CODE, "carrier": "postnl", "postcode": "1234 ab"})
        out += parcels.track({"code": "garbled"}, f"<{BOL}>") + parcels.overview()
        self.assertNotIn("1234AB", out)
        self.assertNotIn("mailtoken", out)
        self.assertEqual([p["postcode"] for p in parcels._load()][0], "1234AB")
        self.assertEqual(parcels._load()[1]["link"], BOL)  # from his message, not the model's copy

    def test_parcel_abroad_uses_its_country_and_postcode(self):
        seen = []
        self.spy(seen)
        parcels.track({"code": "LW000000002NL", "carrier": "postnl"})  # no postcode yet: his own as before
        parcels.track({"code": "LW000000002NL", "carrier": "postnl", "postcode": "DE-10115", "country": "de"})
        self.assertEqual((seen[1]["country"], seen[1]["postcode"]), ("DE", "10115"))
        self.assertEqual([(p["country"], p["postcode"]) for p in parcels._load()], [("DE", "10115")])
        self.assertNotEqual(seen[0]["country"], "DE")

    def test_foreign_postcode_needs_its_country(self):
        self.assertEqual(parcels.clean_postcode("21000"), "")  # dutch rules without a country
        self.assertEqual(parcels.clean_postcode("21000", "HR"), "21000")
        self.assertEqual(parcels.clean_postcode("SW1A 1AA", "GB"), "SW1A1AA")
        self.assertEqual(parcels.clean_postcode("abc", "DE"), "")
        self.assertEqual(parcels.clean_country("Croatia"), "")
        with mock.patch.object(config, "PARCEL_POSTCODE", "1234AB"):
            seen = []
            self.spy(seen)
            parcels.track({"code": "LW000000001NL", "carrier": "postnl", "country": "HR"})
        self.assertEqual(seen[0]["postcode"], "")  # his own postcode never goes with a parcel abroad

    def test_ampere_code_needs_the_link(self):
        for args in ({"code": "AMPBFSD00123456789"}, {"code": "123456789", "carrier": "ampere"}):
            self.assertIn("link", parcels.track(args))
        self.assertEqual(parcels._load(), [])

    def test_twice_is_one_parcel(self):
        self.carriers(postnl=snap("in_transit"))
        parcels.track({"code": CODE, "carrier": "postnl"})
        self.assertIn("already", parcels.track({"code": CODE, "carrier": "postnl", "name": "lamp"}))
        self.assertEqual([p["name"] for p in parcels._load()], ["lamp"])

    def test_already_delivered_or_unreachable_saves_nothing(self):
        self.carriers(postnl=[snap("delivered"), OSError("down")])
        self.assertIn("already there", parcels.track({"code": CODE, "carrier": "postnl"}))
        self.assertIn("nothing was saved", parcels.track({"code": CODE, "carrier": "postnl"}))
        self.assertEqual(parcels._load(), [])

    def test_untrack(self):
        self.carriers(postnl=snap("in_transit"))
        parcels.track({"code": CODE, "carrier": "postnl", "name": "lamp"})
        self.assertIn("no single", parcels.untrack("9"))
        self.assertIn("lamp", parcels.untrack("#1"))
        self.assertEqual(parcels._load(), [])


class Poll(State):
    def start(self, *answers):
        self.carriers(postnl=[snap("in_transit"), *answers])
        parcels.track({"code": CODE, "carrier": "postnl", "name": "lamp"})

    def test_news_once_and_held_until_told(self):
        out = snap("out_for_delivery", TOMORROW, TOMORROW + datetime.timedelta(hours=2))
        self.start(snap("in_transit"), out, out, out)
        self.assertEqual(parcels.poll(), [])
        self.assertEqual(len(parcels.poll()), 1)
        due = parcels.poll()  # the first dm never went out: still due
        self.assertEqual(len(due), 1)
        parcels.mark_told(due)
        self.assertEqual(parcels.poll(), [])

    def test_delivered_is_told_and_dropped(self):
        self.start(snap("delivered"))
        parcels.mark_told(parcels.poll())
        self.assertEqual(parcels._load(), [])

    def test_outage_and_forgotten_code_change_nothing(self):
        self.start(OSError("down"), snap("not_found"))
        self.assertEqual(parcels.poll() + parcels.poll(), [])
        self.assertEqual(parcels._load()[0]["last"]["status"], "in_transit")

    def test_gives_up(self):
        self.start(snap("in_transit"))
        self.age(31)
        self.assertEqual(parcels.poll()[0]["last"]["status"], "gave_up")

    def test_dead_link_only_after_a_few_checks(self):
        self.start(*[parcels.DeadLink("x")] * parcels.DEAD_CHECKS)
        for _ in range(parcels.DEAD_CHECKS - 1):
            self.assertEqual(parcels.poll(), [])
        self.assertEqual(parcels.poll()[0]["last"]["status"], "gave_up")

    def test_checked_more_often_while_out_for_delivery(self):
        def due(status, minutes, dead=0):
            with mock.patch.dict(parcels._tried, {1: 1000.0}), \
                    mock.patch.object(parcels.time, "monotonic", return_value=1000.0 + minutes * 60):
                return parcels._due({"id": 1, "last": snap(status), "dead": dead})

        self.assertTrue(due("out_for_delivery", 3))
        self.assertFalse(due("out_for_delivery", 1))
        self.assertFalse(due("in_transit", 12))
        self.assertTrue(due("in_transit", 15))
        self.assertFalse(due("out_for_delivery", 3, dead=1))

    def test_a_failed_check_waits_its_turn_too(self):
        self.start(OSError("down"))  # a second call to the carrier would run out of answers
        parcels._tried.clear()
        self.assertEqual(parcels.poll(parcels._due) + parcels.poll(parcels._due), [])
        self.assertEqual(parcels._postnl.call_count, 2)  # track + one check

    def test_window_news(self):
        hour = datetime.timedelta(hours=1)
        told = snap("in_transit", TOMORROW, TOMORROW + 2 * hour)
        self.assertFalse(parcels.news(told, snap("in_transit")))
        self.assertFalse(parcels.news(told, snap("in_transit", TOMORROW + hour / 6, TOMORROW + 2 * hour)))
        self.assertTrue(parcels.news(told, snap("in_transit", TOMORROW + hour, TOMORROW + 3 * hour)))
        self.assertTrue(parcels.news(snap("in_transit"), told))


class Words(State):
    def item(self):
        last = snap("out_for_delivery", TOMORROW, TOMORROW + datetime.timedelta(hours=2), text="Bezorger is onderweg")
        return {"id": 1, "name": "lamp", "carrier": "postnl", "code": CODE, "postcode": "1234AB", "link": "",
                "told": snap("in_transit"), "last": last}

    def compose(self, reply):
        with mock.patch("bot.oneshot.complete", return_value=reply) as comp, \
                mock.patch("bot.oneshot.remember_facts") as facts:
            return parcels.compose_message([self.item()]), comp.call_args[0][0] + facts.call_args[0][1]

    def test_goes_through_the_persona(self):
        text, sent = self.compose("your lamp is on the van,\n\ntomorrow 13:00-15:00")
        self.assertEqual(text, "your lamp is on the van,\ntomorrow 13:00-15:00")
        self.assertNotIn("1234AB", sent)
        self.assertNotIn(CODE, sent)

    def test_a_new_time_does_not_repeat_the_rest(self):
        hour = datetime.timedelta(hours=1)
        p = {**self.item(), "name": "", "told": snap("out_for_delivery", TOMORROW, TOMORROW + 2 * hour, sender="Shop"),
             "last": snap("out_for_delivery", TOMORROW + hour, TOMORROW + 2 * hour, sender="Shop")}
        for followed, name in (([p], "the parcel"), ([p, p], "the Shop parcel")):  # two: say which one
            parcels._save(followed)
            with mock.patch("bot.oneshot.complete", return_value=None) as comp, mock.patch("bot.oneshot.remember_facts"):
                self.assertEqual(parcels.compose_message([p]), f"{name}: new delivery time tomorrow 14:00-15:00")
            facts = comp.call_args[0][0].split("facts:\n")[1]
            self.assertEqual(facts, f"- {name}: new delivery time tomorrow 14:00-15:00 (it was tomorrow 13:00-15:00)")

    def test_a_parcel_he_sends_abroad_is_not_named_after_himself(self):
        p = {**self.item(), "name": "", "country": "HR", "last": snap("in_transit", sender="Matthias L")}
        self.assertEqual(parcels.label(p), "the postnl parcel to HR")
        self.assertNotIn("Matthias L", parcels.describe({**p, "name": "gift"}))

    def test_a_window_of_several_days(self):
        now = datetime.datetime(2026, 12, 29, 18, 0, tzinfo=AMSTERDAM_TZ)
        s = {"from": "2027-01-02T00:00:00+01:00", "to": "2027-01-04T23:59:59+01:00"}
        self.assertEqual(parcels.when(s, now), "sat 2 jan to mon 4 jan")
        self.assertEqual(parcels.when({**s, "to": "2027-01-02T23:59:59+01:00"}, now), "sat 2 jan")

    def test_plain_when_the_model_fails_or_drops_the_time(self):
        for reply in (None, "your lamp is coming"):
            self.assertEqual(self.compose(reply)[0],
                             "lamp: out for delivery, the driver is on the way, expected tomorrow 13:00-15:00")


class Guards(State):
    def call(self, args, prompt="", user=None, origin=DM):
        with mock.patch.object(parcels, "track", return_value="T") as track, \
                mock.patch.object(parcels, "overview", return_value="L"):
            out = tools.run_tool("parcels", args, user_prompt=prompt, user_id=user or config.USER_ID, origin=origin)
        return out, track.called

    def test_times_come_with_the_24_hour_rule(self):
        for result, noted in (("expected today 17:50-20:10", True), ("not following any parcels.", False)):
            with mock.patch.object(parcels, "overview", return_value=result):
                out = tools.run_tool("parcels", {"action": "list"}, user_id=config.USER_ID, origin=DM)
            self.assertEqual("24-hour" in out, noted)

    def test_only_matthias_only_dm(self):
        self.assertIn("only matthias", self.call({"action": "list"}, user="UOTHER")[0])
        self.assertIn("private", self.call({"action": "list"}, origin={"is_dm": False, "channel": "C1"})[0])

    def test_track_needs_a_parcel_in_his_message(self):
        for prompt in (CODE, "JVGL 06232451000024", f"<{BOL}>", "it's dhl", "1234 ab"):
            self.assertEqual(self.call({"action": "track", "code": CODE}, prompt), ("T", True), prompt)
        self.assertFalse(self.call({"action": "track", "code": CODE}, "lol nice")[1])


if __name__ == "__main__":
    unittest.main()
