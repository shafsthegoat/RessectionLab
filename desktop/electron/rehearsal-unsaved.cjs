'use strict';
// Navigation is allowed only after an explicit discard or a successful save.
class RehearsalUnsaved {
  constructor(ask) { this.ask = ask; this.dirty = false; this.suspended = false; }
  // Resuming the saved state of a prepared field is not a user change (Rehearse does it by itself when the field opens).
  // The Sandbox is free practice with no save: while it is on, its commits never make the workspace unsaved.
  changed(request, result) {
    if (this.suspended) return;
    if (!request.source && result && result.changed !== false && !['inspect','resumeSavedState','preview','previewApproach','previewStrategy'].includes(request.command) && result.outcome?.status !== 'rejected') this.dirty = true;
  }
  saved() { this.dirty = false; }
  async allowNavigation() {
    return !this.dirty || await this.ask();
  }
  installed() { this.dirty = false; }
}
module.exports = { RehearsalUnsaved };
