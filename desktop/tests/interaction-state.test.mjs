import assert from "node:assert/strict";
import { test } from "node:test";
import { isOperationCancelled } from "../src/operation-feedback.ts";

test("IPC-wrapped cancellation stays neutral but a failed cancellation acknowledgement is an error", () => {
  assert.equal(
    isOperationCancelled(
      new Error(
        "Error invoking remote method 'research:replay': Error: Operation cancelled",
      ),
    ),
    true,
  );
  assert.equal(
    isOperationCancelled(new Error("Cancellation request timed out")),
    false,
  );
  assert.equal(isOperationCancelled(new Error("An operation failed")), false);
});
