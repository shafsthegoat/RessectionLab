'use strict';
const path = require('node:path');
const fs = require('node:fs');

/** Hidden Sandbox diagnostic only. RunTask measures real scheduler work, including
 * rendering and other tasks that have no JS instrumentation. Marks in this exact
 * renderer tie the Chromium clock to performance.now(). No samples or screenshots. */
async function tracePage(wc, js, output) {
  const {contentTracing} = require('electron');
  const pid = wc.getOSProcessId();
  const mark = async name => {
    const at = await js(`performance.mark(${JSON.stringify(name)}).startTime`);
    return {name, at};
  };
  await contentTracing.startRecording({
    included_categories: ['toplevel', 'blink.user_timing'], excluded_categories: ['*'],
    included_process_ids: [pid], recording_mode: 'record-until-full', trace_buffer_size_in_kb: 524288,
  });
  const start = await mark('resectionlab-page-begin');
  await js('window.__tracePageOccupancy = true');
  return async () => {
    const end = await mark('resectionlab-page-end');
    await js('delete window.__tracePageOccupancy');
    const buffer = await contentTracing.getTraceBufferUsage();
    await contentTracing.stopRecording(path.join(output, 'page-trace.json'));
    fs.writeFileSync(path.join(output, 'page-clock.json'),
      JSON.stringify({pid, start, end, buffer}, null, 2) + '\n');
  };
}
module.exports = {tracePage};
