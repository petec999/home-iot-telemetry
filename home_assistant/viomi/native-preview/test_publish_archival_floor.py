"""Synthetic tests for the one-shot private MQTT status publisher."""
from __future__ import annotations
import contextlib
import io
import json
import unittest
from unittest import mock

import publish_archival_floor as runner
import mqtt_floor_advisory as channel
from test_mqtt_floor_advisory import fixture,NOW

class PublishTests(unittest.TestCase):
    def test_completed_readonly_capture_publishes_only_sanitized_state(self):
        def observe():
            item=fixture()
            item["raw_file"]="NEVER_PUBLISH"
            print(json.dumps(item))
            return 0
        output=io.StringIO()
        with (mock.patch.object(runner.observer,"main",side_effect=observe),
              mock.patch.object(runner.time,"time",return_value=NOW),
              mock.patch.object(runner.channel,"publish",return_value={
                "result":"published_readonly_advisory",
                "archive_content_candidate":"parter","robot_commands":0,
                "floor_control_changed":False}) as publish,
              contextlib.redirect_stdout(output)):
            code=runner.main()
        self.assertEqual(code,0)
        self.assertEqual(publish.call_count,1)
        self.assertEqual(publish.call_args.kwargs["now"],NOW)
        self.assertIn("NEVER_PUBLISH",json.dumps(publish.call_args.args[0]))
        # The strict allowlist in channel.publish is the only egress path.
        self.assertEqual(json.loads(output.getvalue())["outcome"],"completed")

    def test_observer_refusal_does_not_publish(self):
        def refuse():
            print(json.dumps({"outcome":"refused",
                              "failed_stage":"first_docked_guard",
                              "error_type":"ValueError"}))
            return 2
        output=io.StringIO()
        with (mock.patch.object(runner.observer,"main",side_effect=refuse),
              mock.patch.object(runner.channel,"publish") as publish,
              contextlib.redirect_stdout(output)):
            rc=runner.main()
        self.assertEqual(rc,2)
        publish.assert_not_called()
        result=json.loads(output.getvalue())
        self.assertEqual(result["failed_stage"],"first_docked_guard")
        self.assertFalse(result["published"])
        self.assertFalse(result["navigation_authorized"])

    def test_mqtt_failure_is_redacted_and_refused(self):
        def observe():
            print(json.dumps(fixture()))
            return 0
        output=io.StringIO()
        with (mock.patch.object(runner.observer,"main",side_effect=observe),
              mock.patch.object(runner.channel,"publish",
                                side_effect=ValueError("PRIVATE_SECRET_IN_ERROR")),
              contextlib.redirect_stdout(output)):
            rc=runner.main()
        self.assertEqual(rc,2)
        result=json.loads(output.getvalue())
        self.assertEqual(result["failed_stage"],"sanitization_or_mqtt")
        self.assertEqual(result["error_type"],"ValueError")
        self.assertNotIn("PRIVATE_SECRET_IN_ERROR",output.getvalue())

if __name__=="__main__":
    unittest.main()
