"""The tests of history. See docs/modules/history.md, Acceptance."""

import datetime
import os
import tempfile
import unittest

from tally import history
from tally.history import Change

PLUS_ONE = datetime.timezone(datetime.timedelta(hours=1))
MINUS_FIVE = datetime.timezone(datetime.timedelta(hours=-5))
UTC = datetime.timezone.utc
DAY = datetime.date(2026, 12, 8)
# The person's own time zone, which `commands` will give `on_day`.
ZONE = PLUS_ONE


def at(hour, minute, second=0, zone=PLUS_ONE, day=8):
    return datetime.datetime(2026, 12, day, hour, minute, second,
                             tzinfo=zone)


class InAFolder(unittest.TestCase):
    """Gives each test an empty folder, a tally path and its history."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.tally = os.path.join(self.folder, "tally.json")
        self.path = os.path.join(self.folder, "tally.history")

    def write(self, text):
        with open(self.path, "w", encoding="utf-8", newline="") as file:
            file.write(text)

    def read(self):
        with open(self.path, encoding="utf-8", newline="") as file:
            return file.read()


COFFEE = '{"at": "2026-12-08T08:14:03+00:00", "name": "coffee", "by": 1}'
BOXES = '{"at": "2026-12-08T09:00:00+00:00", "name": "boxes", "by": -2}'


class Record(InAFolder):

    def test_a_change_is_one_line_beside_the_tally(self):
        history.record(self.tally, Change(at(9, 14, 3), "coffee", 1))
        self.assertEqual(os.listdir(self.folder), ["tally.history"])
        self.assertEqual(self.read(), COFFEE + "\n")

    def test_the_time_is_kept_in_utc_to_the_second(self):
        moment = at(23, 59, 30, zone=MINUS_FIVE).replace(microsecond=999999)
        history.record(self.tally, Change(moment, "boxes", -3))
        self.assertEqual(
            self.read(),
            '{"at": "2026-12-09T04:59:30+00:00", "name": "boxes", '
            '"by": -3}\n')

    def test_a_time_with_no_utc_is_refused_and_nothing_written(self):
        for moment in (datetime.datetime.min.replace(tzinfo=PLUS_ONE),
                       datetime.datetime.max.replace(tzinfo=MINUS_FIVE)):
            with self.subTest(moment):
                with self.assertRaises(history.HistoryError):
                    history.record(self.tally, Change(moment, "coffee", 1))
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_name_is_kept_as_written(self):
        history.record(self.tally, Change(at(9, 0), 'smörgås "x"\n', 2))
        self.assertEqual(
            self.read(),
            '{"at": "2026-12-08T08:00:00+00:00", '
            '"name": "smörgås \\"x\\"\\n", "by": 2}\n')

    def test_the_history_is_found_from_the_tally_file_name(self):
        tally = os.path.join(self.folder, "week.json")
        history.record(tally, Change(at(9, 14, 3), "coffee", 1))
        self.assertEqual(os.listdir(self.folder), ["week.history"])

    def test_what_was_recorded_before_is_kept(self):
        self.write(COFFEE + "\n")
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        history.record(self.tally, Change(at(9, 14, 3), "coffee", 1))
        self.assertEqual(self.read(), COFFEE + "\n" + BOXES + "\n"
                         + COFFEE + "\n")

    def test_what_is_not_a_change_is_refused_and_nothing_written(self):
        self.write(COFFEE + "\n")
        naive = datetime.datetime(2026, 12, 8, 9, 0)
        for change in (Change(at(9, 0), 7, 1),
                       Change(at(9, 0), None, 1),
                       Change(at(9, 0), "coffee", 0),
                       Change(at(9, 0), "coffee", 1.0),
                       Change(at(9, 0), "coffee", "1"),
                       Change(at(9, 0), "coffee", True),
                       Change(naive, "coffee", 1),
                       Change(datetime.date(2026, 12, 8), "coffee", 1),
                       Change("2026-12-08T09:00:00+01:00", "coffee", 1),
                       ("coffee", 1)):
            with self.subTest(change):
                with self.assertRaises(history.HistoryError):
                    history.record(self.tally, change)
        self.assertEqual(self.read(), COFFEE + "\n")

    def test_a_name_that_cannot_be_written_is_refused(self):
        with self.assertRaises(history.HistoryError):
            history.record(self.tally, Change(at(9, 0), "caf\udce9", 1))
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_tally_named_as_a_history_is_refused(self):
        tally = os.path.join(self.folder, "week.history")
        with open(tally, "w", encoding="utf-8") as file:
            file.write('{"coffee": 1}\n')
        with self.assertRaises(history.HistoryError) as refused:
            history.record(tally, Change(at(9, 0), "coffee", 1))
        self.assertIn(tally, str(refused.exception))
        with open(tally, encoding="utf-8") as file:
            self.assertEqual(file.read(), '{"coffee": 1}\n')

    def test_what_is_not_a_change_makes_no_file(self):
        with self.assertRaises(history.HistoryError):
            history.record(self.tally, Change(at(9, 0), "coffee", 0))
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_history_error_is_a_value_error(self):
        self.assertTrue(issubclass(history.HistoryError, ValueError))


class CutOff(InAFolder):

    def test_a_line_cut_off_halfway_is_dropped(self):
        for cut in ('{"at": "2026-12-08T10:00:00+01:00", "na',
                    '{"at": "2026-12-08T10:00:00+01:00", "name": "boxes"}',
                    '{"at": "2026-12-08T10:00', "{", " "):
            with self.subTest(cut):
                self.write(COFFEE + "\n" + cut)
                history.record(self.tally, Change(at(10, 0), "boxes", -2))
                self.assertEqual(self.read(), COFFEE + "\n" + BOXES + "\n")

    def test_a_cut_line_in_a_form_record_never_writes_is_dropped(self):
        for cut in ('{"at": "2026-12-08T10:00:00.5+01:00", "name": "x", '
                    '"by": 1}',
                    '{"at": "2026-12-08T10:00:00Z", "name": "x", "by": 1}',
                    '{"at": "20261208T100000+0100", "name": "x", "by": 1}',
                    '{"at": "2026-12-08T10:00+01:00", "name": "x", "by": 1}'):
            with self.subTest(cut):
                self.write(COFFEE + "\n" + cut)
                history.record(self.tally, Change(at(10, 0), "boxes", -2))
                self.assertEqual(self.read(), COFFEE + "\n" + BOXES + "\n")

    def test_a_line_cut_inside_a_letter_is_dropped(self):
        whole = COFFEE.replace("coffee", "smörgås").encode()
        with open(self.path, "wb") as file:
            file.write(COFFEE.encode() + b"\n" + whole[:whole.index(b"\xc3") + 1])
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), COFFEE + "\n" + BOXES + "\n")

    def test_a_file_that_is_only_a_cut_line_is_emptied_first(self):
        self.write('{"at": "2026-12')
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), BOXES + "\n")

    def test_a_whole_change_with_no_end_of_line_is_kept(self):
        self.write(COFFEE + "\n" + COFFEE)
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), COFFEE + "\n" + COFFEE + "\n"
                         + BOXES + "\n")

    def test_a_long_history_is_kept_whole_before_a_cut_line(self):
        lines = COFFEE + "\n"
        self.write(lines * 2000 + '{"at"')
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), lines * 2000 + BOXES + "\n")

    def test_a_long_cut_line_is_dropped_whole(self):
        cut = '{"at": "2026-12-08T10:00:00+01:00", "name": "' + "x" * 10000
        for before in (COFFEE + "\n", ""):
            with self.subTest(before=before):
                self.write(before + cut)
                history.record(self.tally, Change(at(10, 0), "boxes", -2))
                self.assertEqual(self.read(), before + BOXES + "\n")

    def test_a_long_whole_change_with_no_end_of_line_is_kept(self):
        long = COFFEE.replace("coffee", "x" * 10000)
        self.write(COFFEE + "\n" + long)
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), COFFEE + "\n" + long + "\n"
                         + BOXES + "\n")

    def test_on_day_passes_over_a_line_cut_off_halfway(self):
        for cut in ('{"at": "2026-12-08T10:00:00+01:00", "na',
                    '{"at": "2026-12-08T10:00:00Z", "name": "x", "by": 1}',
                    "{", " "):
            with self.subTest(cut):
                self.write(COFFEE + "\n" + cut)
                self.assertEqual(history.on_day(self.tally, DAY, ZONE),
                                 [Change(at(9, 14, 3), "coffee", 1)])

    def test_on_day_passes_over_a_line_cut_inside_a_letter(self):
        whole = COFFEE.replace("coffee", "smörgås").encode()
        with open(self.path, "wb") as file:
            file.write(COFFEE.encode() + b"\n" + whole[:whole.index(b"\xc3") + 1])
        self.assertEqual(history.on_day(self.tally, DAY, ZONE),
                         [Change(at(9, 14, 3), "coffee", 1)])

    def test_on_day_reads_a_file_that_is_only_a_cut_line_as_empty(self):
        self.write('{"at": "2026-12')
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), [])

    def test_on_day_keeps_a_whole_change_with_no_end_of_line(self):
        self.write(COFFEE + "\n" + BOXES)
        self.assertEqual(history.on_day(self.tally, DAY, ZONE),
                         [Change(at(9, 14, 3), "coffee", 1),
                          Change(at(10, 0), "boxes", -2)])


class OneDay(InAFolder):

    def test_a_day_gives_its_changes_in_the_order_recorded(self):
        changes = [Change(at(10, 0), "boxes", -2),
                   Change(at(9, 14, 3), "coffee", 1),
                   Change(at(9, 14, 3), "coffee", 1),
                   Change(at(13, 0, zone=MINUS_FIVE), 'smörgås "x"', 3)]
        for change in changes:
            history.record(self.tally, change)
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), changes)

    def test_a_day_gives_no_other_days_changes(self):
        for change in (Change(at(23, 59, 59, day=7), "coffee", 1),
                       Change(at(9, 0), "boxes", 2),
                       Change(at(0, 0, day=9), "coffee", 1)):
            history.record(self.tally, change)
        self.assertEqual(history.on_day(self.tally, DAY, ZONE),
                         [Change(at(9, 0), "boxes", 2)])

    def test_a_change_belongs_to_the_date_in_the_persons_zone(self):
        late = Change(at(23, 59, zone=MINUS_FIVE), "coffee", 1)
        early = Change(at(0, 30, zone=PLUS_ONE, day=9), "boxes", 1)
        history.record(self.tally, late)
        history.record(self.tally, early)
        ninth = datetime.date(2026, 12, 9)
        self.assertEqual(history.on_day(self.tally, DAY, PLUS_ONE), [])
        self.assertEqual(history.on_day(self.tally, ninth, PLUS_ONE),
                         [late, early])
        self.assertEqual(history.on_day(self.tally, DAY, MINUS_FIVE),
                         [late, early])
        self.assertEqual(history.on_day(self.tally, DAY, UTC), [early])
        self.assertEqual(history.on_day(self.tally, ninth, UTC), [late])

    def test_a_change_comes_back_in_the_persons_zone(self):
        change = Change(at(23, 59, 30, zone=MINUS_FIVE), "boxes", -3)
        history.record(self.tally, change)
        [back] = history.on_day(self.tally, datetime.date(2026, 12, 9),
                                PLUS_ONE)
        self.assertEqual(back, change)
        self.assertEqual(back.at,
                         datetime.datetime(2026, 12, 9, 5, 59, 30,
                                           tzinfo=PLUS_ONE))
        self.assertEqual(back.at.utcoffset(), PLUS_ONE.utcoffset(None))
        self.assertIs(type(back.by), int)

    def test_a_line_kept_with_another_offset_is_the_same_moment(self):
        self.write('{"at": "2026-12-08T23:30:00+01:00", "name": "x", '
                   '"by": 1}\n')
        moment = datetime.datetime(2026, 12, 8, 22, 30, tzinfo=UTC)
        self.assertEqual(history.on_day(self.tally, DAY, UTC),
                         [Change(moment, "x", 1)])
        [back] = history.on_day(self.tally, datetime.date(2026, 12, 9),
                                datetime.timezone(
                                    datetime.timedelta(hours=5)))
        self.assertEqual(back.at.hour, 3)

    def test_a_change_past_the_calendars_end_in_the_zone_is_on_no_day(self):
        self.write('{"at": "9999-12-31T23:30:00+00:00", "name": "x", '
                   '"by": 1}\n' + COFFEE + "\n")
        self.assertEqual(history.on_day(self.tally, DAY, PLUS_ONE),
                         [Change(at(9, 14, 3), "coffee", 1)])
        self.assertEqual(
            len(history.on_day(self.tally, datetime.date(9999, 12, 31),
                               UTC)), 1)

    def test_a_line_with_no_utc_a_datetime_holds_is_on_no_day(self):
        early = '{"at": "0001-01-01T00:30:00+01:00", "name": "x", "by": 1}'
        self.write(early + "\n" + COFFEE + "\n")
        self.assertEqual(history.on_day(self.tally, DAY, PLUS_ONE),
                         [Change(at(9, 14, 3), "coffee", 1)])
        self.write(COFFEE + "\n" + early)
        history.record(self.tally, Change(at(10, 0), "boxes", -2))
        self.assertEqual(self.read(), COFFEE + "\n" + early + "\n"
                         + BOXES + "\n")

    def test_what_is_not_a_time_zone_is_refused(self):
        self.write(COFFEE + "\n")
        for zone in (None, "+01:00", 1, datetime.timedelta(hours=1)):
            with self.subTest(zone):
                with self.assertRaises(history.HistoryError):
                    history.on_day(self.tally, DAY, zone)

    def test_a_time_zone_with_no_offset_is_refused(self):
        class Nowhere(datetime.tzinfo):
            def utcoffset(self, moment):
                return None

        for kept in (COFFEE + "\n", None):
            with self.subTest(kept=kept):
                if kept is None:
                    os.remove(self.path)
                else:
                    self.write(kept)
                with self.assertRaises(history.HistoryError):
                    history.on_day(self.tally, DAY, Nowhere())

    def test_a_day_with_nothing_in_it_is_an_empty_list(self):
        history.record(self.tally, Change(at(9, 0, day=7), "coffee", 1))
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), [])

    def test_an_empty_history_file_is_an_empty_list(self):
        self.write("")
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), [])

    def test_no_history_file_is_an_empty_list(self):
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), [])
        self.assertEqual(os.listdir(self.folder), [])

    def test_the_history_is_found_from_the_tally_file_name(self):
        week = os.path.join(self.folder, "week.json")
        history.record(week, Change(at(9, 0), "coffee", 1))
        self.assertEqual(history.on_day(self.tally, DAY, ZONE), [])
        self.assertEqual(history.on_day(week, DAY, ZONE),
                         [Change(at(9, 0), "coffee", 1)])

    def test_what_is_not_a_day_is_refused(self):
        self.write(COFFEE + "\n")
        for day in (at(9, 0), "2026-12-08", None):
            with self.subTest(day):
                with self.assertRaises(history.HistoryError):
                    history.on_day(self.tally, day, ZONE)

    def test_a_tally_named_as_a_history_is_refused(self):
        tally = os.path.join(self.folder, "week.history")
        with open(tally, "w", encoding="utf-8") as file:
            file.write(COFFEE + "\n")
        with self.assertRaises(history.HistoryError) as refused:
            history.on_day(tally, DAY, ZONE)
        self.assertIn(tally, str(refused.exception))
        self.assertIn("cannot keep its own history", str(refused.exception))


class NotAHistory(InAFolder):

    def assertRefusedAt(self, number):
        with self.assertRaises(history.HistoryError) as refused:
            history.on_day(self.tally, DAY, ZONE)
        message = str(refused.exception)
        self.assertIn(self.path, message)
        self.assertIn(f"line {number}", message)

    def test_a_whole_line_that_is_not_a_change_is_refused(self):
        for line in ("not json",
                     "",
                     "[1, 2]",
                     '{"at": "2026-12-08T10:00:00+01:00", "name": "boxes"}',
                     '{"at": "2026-12-08T10:00:00+01:00", "name": "x", '
                     '"by": 1, "more": 1}',
                     '{"at": "2026-12-08T10:00:00", "name": "x", "by": 1}',
                     '{"at": "2026-12-08T10:00:00Z", "name": "x", "by": 1}',
                     '{"at": "2026-12-08T10:00:00+01:00", "name": 7, "by": 1}',
                     '{"at": "2026-12-08T10:00:00+01:00", "name": "x", "by": 0}',
                     '{"at": "2026-12-08T10:00:00+01:00", "name": "x", '
                     '"by": 1.0}',
                     '{"at": "2026-12-08T10:00:00+01:00", "name": "x", '
                     '"by": true}'):
            with self.subTest(line):
                self.write(COFFEE + "\n" + line + "\n" + BOXES + "\n")
                self.assertRefusedAt(2)

    def test_a_whole_line_from_another_day_is_still_refused(self):
        self.write(COFFEE.replace("12-08", "12-01") + "\n"
                   + COFFEE.replace("12-08", "12-01")[:-1] + "\n"
                   + COFFEE + "\n")
        self.assertRefusedAt(2)

    def test_a_whole_line_that_is_not_text_is_refused(self):
        with open(self.path, "wb") as file:
            file.write(b"\xff\xfe\n" + COFFEE.encode() + b"\n")
        self.assertRefusedAt(1)

    def test_the_file_is_left_as_it_was(self):
        self.write(COFFEE + "\nnot json\n")
        self.assertRefusedAt(2)
        self.assertEqual(self.read(), COFFEE + "\nnot json\n")


if __name__ == "__main__":
    unittest.main()
