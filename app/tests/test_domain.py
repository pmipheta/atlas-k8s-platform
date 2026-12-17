import unittest

from atlas_incident.domain import Status, can_transition, parse_severity, parse_status


class DomainTests(unittest.TestCase):
    def test_parse_severity(self):
        for raw, expected in [("sev1", "sev1"), (" SEV2 ", "sev2"), ("Sev3", "sev3"), ("sev4", "sev4")]:
            self.assertEqual(parse_severity(raw).value, expected)
        for raw in ("", "sev0", "sev5", "critical"):
            with self.assertRaises(ValueError):
                parse_severity(raw)

    def test_parse_status(self):
        for raw, expected in [("investigating", Status.INVESTIGATING), (" IDENTIFIED ", Status.IDENTIFIED), ("Monitoring", Status.MONITORING), ("resolved", Status.RESOLVED)]:
            self.assertIs(parse_status(raw), expected)
        for raw in ("", "open", "closed"):
            with self.assertRaises(ValueError):
                parse_status(raw)

    def test_transition_matrix(self):
        s = Status
        expected = {
            s.INVESTIGATING: {s.INVESTIGATING, s.IDENTIFIED, s.MONITORING, s.RESOLVED},
            s.IDENTIFIED: {s.IDENTIFIED, s.MONITORING, s.RESOLVED},
            s.MONITORING: {s.MONITORING, s.RESOLVED},
            s.RESOLVED: set(),
        }
        for current in s:
            for target in s:
                self.assertEqual(can_transition(current, target), target in expected[current], f"{current} -> {target}")


if __name__ == "__main__":
    unittest.main()
