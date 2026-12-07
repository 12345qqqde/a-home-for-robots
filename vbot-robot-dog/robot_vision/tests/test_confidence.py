import unittest

from robot_vision.core.confidence import Action, Cascade, Policy, classify


class TestClassify(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(execute=0.7, retry_capture=0.5, change_view=0.3)

    def test_high_confidence_executes(self):
        self.assertIs(classify(0.9, self.policy).action, Action.EXECUTE)
        self.assertIs(classify(0.7, self.policy).action, Action.EXECUTE)

    def test_medium_confidence_retries(self):
        self.assertIs(classify(0.6, self.policy).action, Action.RETRY_CAPTURE)
        self.assertIs(classify(0.5, self.policy).action, Action.RETRY_CAPTURE)

    def test_low_confidence_changes_view(self):
        self.assertIs(classify(0.4, self.policy).action, Action.CHANGE_VIEW)

    def test_very_low_confidence_aborts(self):
        self.assertIs(classify(0.1, self.policy).action, Action.ABORT)

    def test_invalid_policy_rejected(self):
        with self.assertRaises(ValueError):
            Policy(execute=0.3, retry_capture=0.5)


class TestCascade(unittest.TestCase):
    def test_retries_escalate_to_abort(self):
        cascade = Cascade(Policy(execute=0.7, abort_after_retries=3))
        self.assertIs(cascade.evaluate(0.6, "detection").action, Action.RETRY_CAPTURE)
        self.assertIs(cascade.evaluate(0.6, "detection").action, Action.RETRY_CAPTURE)
        self.assertIs(cascade.evaluate(0.6, "detection").action, Action.ABORT)
        self.assertEqual(cascade.retries("detection"), 3)

    def test_success_resets_counter(self):
        cascade = Cascade(Policy(execute=0.7, abort_after_retries=3))
        cascade.evaluate(0.6, "detection")
        cascade.evaluate(0.9, "detection")
        self.assertEqual(cascade.retries("detection"), 0)

    def test_stages_are_independent(self):
        cascade = Cascade(Policy(execute=0.7))
        cascade.evaluate(0.6, "detection")
        self.assertEqual(cascade.retries("grasp"), 0)

    def test_reset_clears(self):
        cascade = Cascade(Policy(execute=0.7))
        cascade.evaluate(0.6, "detection")
        cascade.reset()
        self.assertEqual(cascade.snapshot(), {})


if __name__ == "__main__":
    unittest.main()
