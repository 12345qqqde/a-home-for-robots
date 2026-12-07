import unittest

from robot_vision.core.state_machine import Event, MissionMachine, State


class TestMissionMachine(unittest.TestCase):
    def test_happy_path(self):
        m = MissionMachine()
        self.assertEqual(m.transition(Event.START), State.AUTHENTICATING)
        self.assertEqual(m.transition(Event.AUTHORIZED), State.SCANNING)
        self.assertEqual(m.transition(Event.BLOCK_FOUND), State.SELECTING)
        self.assertEqual(m.transition(Event.GRASP_SELECTED), State.APPROACHING)
        self.assertEqual(m.transition(Event.REACHED), State.GRASPING)
        self.assertEqual(m.transition(Event.GRASP_CLOSED), State.VERIFYING)
        self.assertEqual(m.transition(Event.HOLD_CONFIRMED), State.PLACING)
        self.assertEqual(m.transition(Event.PLACED), State.DONE)
        self.assertTrue(m.terminal)

    def test_unauthorized_goes_fault(self):
        m = MissionMachine()
        m.transition(Event.START)
        self.assertEqual(m.transition(Event.UNAUTHORIZED), State.FAULT)
        self.assertTrue(m.terminal)

    def test_illegal_transition_blocked(self):
        m = MissionMachine()
        self.assertIsNone(m.transition(Event.PLACED))
        self.assertEqual(m.state, State.IDLE)
        self.assertIn("非法迁移", m.message)

    def test_hold_lost_returns_to_scan_and_counts(self):
        m = MissionMachine()
        m.transition(Event.START)
        m.transition(Event.AUTHORIZED)
        m.transition(Event.BLOCK_FOUND)
        m.transition(Event.GRASP_SELECTED)
        m.transition(Event.REACHED)
        m.transition(Event.GRASP_CLOSED)
        self.assertEqual(m.transition(Event.HOLD_LOST), State.SCANNING)
        self.assertEqual(m.attempt, 1)

    def test_reset_from_fault(self):
        m = MissionMachine()
        m.transition(Event.START)
        m.transition(Event.UNAUTHORIZED)
        self.assertEqual(m.transition(Event.RESET), State.IDLE)
        self.assertEqual(m.attempt, 0)

    def test_abort_from_any_state(self):
        for state in State:
            m = MissionMachine()
            m.state = state
            self.assertEqual(m.transition(Event.ABORT), State.FAULT)


if __name__ == "__main__":
    unittest.main()
