"""Tests for the evidence viewer's arrival, entry-point, Threads and view
switch wiring.

Static tests pin the markup contract (every inline handler must resolve to a
defined function). Behaviour tests evaluate the real inline script under node
against a small DOM and vis stub, in the same style as the existing viewer
probes in test_evidence_template.py. They skip when node is unavailable.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import pytest

VIEWER = REPO_ROOT / "templates" / "evidence" / "viewer.html"

ENTRY_IDS = [
    "entry-claims", "entry-questions", "entry-open",
    "entry-changed", "entry-blocked", "entry-everything",
]
ENTRY_KEYS = ["claims", "questions", "open", "changed", "blocked", "everything"]
READINESS_CLASSES = [
    "answered-unrecorded", "unblocked", "answerable-from-disk",
    "needs-compute", "blocked", "frontier", "undeveloped",
]


def _source() -> str:
    return VIEWER.read_text(encoding="utf-8")


def _script() -> str:
    blocks = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", _source(), re.S)
    assert blocks, "evidence viewer has no inline script blocks"
    return "\n".join(blocks)


_STUB_PRELUDE = r"""
function makeEl(tag) {
  const classes = new Set();
  const el = {
    tagName: (tag || 'div').toUpperCase(),
    children: [], style: {}, value: '', innerHTML: '', textContent: '',
    disabled: false, scrollTop: 0, scrollHeight: 0, checked: false, dataset: {},
    offsetWidth: 40, offsetHeight: 12, clientHeight: 800, parentNode: null,
    classList: {
      add: function (...cs) { cs.forEach(c => classes.add(c)); },
      remove: function (...cs) { cs.forEach(c => classes.delete(c)); },
      toggle: function (c, force) {
        if (force === undefined) { classes.has(c) ? classes.delete(c) : classes.add(c); }
        else if (force) { classes.add(c); } else { classes.delete(c); }
      },
      contains: function (c) { return classes.has(c); }
    },
    setAttribute: function (k, v) { this['_attr_' + k] = v; },
    getAttribute: function (k) { return this['_attr_' + k] || null; },
    removeAttribute: function (k) { delete this['_attr_' + k]; },
    addEventListener: function () {}, removeEventListener: function () {},
    appendChild: function (child) { child.parentNode = this; this.children.push(child); return child; },
    removeChild: function (child) { this.children = this.children.filter(c => c !== child); child.parentNode = null; return child; },
    focus: function () {}, select: function () {},
    querySelector: function () { return makeEl(); },
    querySelectorAll: function () { return []; },
    getBoundingClientRect: function () { return { width: 1600, height: 900, left: 0, right: 200, top: 0, bottom: 900 }; },
    scrollIntoView: function () {}
  };
  Object.defineProperty(el, 'className', {
    get: function () { return Array.from(classes).join(' '); },
    set: function (v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach(c => classes.add(c)); }
  });
  Object.defineProperty(el, 'id', {
    get: function () { return this._id || ''; },
    set: function (v) { this._id = v; REGISTRY[v] = this; }
  });
  return el;
}
const REGISTRY = {};
globalThis.document = {
  getElementById: function (id) {
    if (!REGISTRY[id]) { const el = makeEl(); el.id = id; }
    return REGISTRY[id];
  },
  createElement: function (tag) { return makeEl(tag); },
  querySelector: function () { return makeEl(); },
  querySelectorAll: function () { return []; },
  addEventListener: function () {},
  body: makeEl('body'), documentElement: makeEl('html'), title: ''
};
globalThis.window = globalThis;
globalThis.addEventListener = function () {};
globalThis.matchMedia = function () { return { matches: false }; };
globalThis.getComputedStyle = function () { return { display: 'block' }; };
globalThis.requestAnimationFrame = function (fn) { return setTimeout(fn, 0); };
globalThis.cancelAnimationFrame = function (id) { clearTimeout(id); };
globalThis.location = { search: '', href: '', hash: '' };
globalThis.navigator = {};
globalThis.vis = {
  Network: function () { return { on: function () {}, once: function () {}, fit: function () {} }; },
  DataSet: function (rows) {
    this.rows = {};
    (rows || []).forEach(r => { this.rows[r.id] = Object.assign({}, r); });
    this.update = function (updates) {
      updates.forEach(u => { this.rows[u.id] = Object.assign({}, this.rows[u.id] || {}, u); });
    };
    this.get = function () { return Object.values(this.rows); };
    this.add = function () {};
  }
};
globalThis.fetch = function () { return Promise.reject(new Error('offline')); };
"""


def _probe(tmp_path: Path, harness: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available; cannot execute the viewer script")
    script = tmp_path / "viewer_probe.js"
    script.write_text(_STUB_PRELUDE + _script() + harness, encoding="utf-8")
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, f"viewer script failed under node:\n{result.stderr}"
    # The harness prints one JSON document; console.log diagnostics from the
    # viewer itself may follow it, so decode only the first document.
    text = result.stdout.strip()
    return json.JSONDecoder().raw_decode(text)[0]


_NODES_JS = r"""
function mkNodes() {
  return [
    { id: 'h-2', label: 'H two', entityType: 'hypothesis', nodeType: 'claim', status: 'untested', asserted: Date.UTC(2025, 1, 1), shape: 'diamond', size: 20, data: {} },
    { id: 'h-1', label: 'H one', entityType: 'hypothesis', nodeType: 'claim', status: 'supported', asserted: Date.UTC(2025, 0, 1), shape: 'diamond', size: 20, data: {} },
    { id: 'f-1', label: 'F one', entityType: 'finding', nodeType: 'claim', status: 'supported', asserted: Date.UTC(2025, 0, 1), shape: 'dot', size: 20, data: {} },
    { id: 'f-2', label: 'F two', entityType: 'finding', nodeType: 'claim', status: 'refuted', asserted: Date.UTC(2025, 0, 1), shape: 'dot', size: 20, data: {} },
    { id: 'q-1', label: 'Q: open thing?', entityType: 'question', nodeType: 'claim', status: 'open', asserted: null, shape: 'circle', size: 20, data: {} },
    { id: 'run-1', label: 'Run one', entityType: 'run', nodeType: 'run', status: null, asserted: Date.UTC(2025, 0, 1), shape: 'square', size: 16, data: {} }
  ];
}
"""


def test_viewer_contains_the_entry_points_and_view_switch():
    source = _source()
    for element_id in ENTRY_IDS:
        assert f'id="{element_id}"' in source, f"viewer is missing #{element_id}"
    for key in ENTRY_KEYS:
        assert f"applyEntryPoint('{key}')" in source
    for element_id in ("btn-explore", "view-network", "view-index",
                       "search", "search-status", "graph-select",
                       "readiness-chips", "fruit-panel", "axis-overlay",
                       "timeline-bar", "timeline"):
        assert f'id="{element_id}"' in source, f"viewer is missing #{element_id}"
    assert 'value="threads"' in source
    for cls in READINESS_CLASSES:
        assert cls in source, f"viewer is missing readiness class {cls}"


def test_every_inline_handler_is_defined():
    source = _source()
    handlers = set(re.findall(r'on(?:click|change|input|submit)="([A-Za-z_$][\w$]*)\(', source))
    defined = set(re.findall(r"function\s+([A-Za-z_$][\w$]*)", source))
    missing = handlers - defined
    assert not missing, f"inline handlers with no definition: {sorted(missing)}"
    for name in ("toggleExplore", "applyEntryPoint", "setViewMode", "selectGraph",
                 "applyOrderedLayout", "updateSearchStatus", "loadAndInitialize"):
        assert name in defined, f"viewer does not define {name}()"


def test_viewer_inline_script_parses(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not available; cannot check the viewer script")
    script = tmp_path / "viewer_script.js"
    script.write_text(_script(), encoding="utf-8")
    result = subprocess.run([node, "--check", str(script)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, f"node --check failed:\n{result.stderr}"


def test_missing_threads_file_degrades_with_a_warning_not_an_error():
    script = _script()
    body = re.search(r"async function loadThreadsReport\(\) \{(.*?)\n        \}", script, re.S)
    assert body, "viewer has no loadThreadsReport()"
    assert "console.warn" in body.group(1)
    assert "console.error" not in body.group(1)
    assert "_data/threads.json" in script


def test_ordered_layout_is_deterministic_and_ordered(tmp_path):
    probe = _probe(tmp_path, _NODES_JS + r"""
let nodes = mkNodes();
const ok = applyOrderedLayout(nodes);
const snap1 = {}; nodes.forEach(n => { snap1[n.id] = [n.x, n.y]; });
nodes.forEach(n => { n.x = 99999; n.y = -99999; });
applyOrderedLayout(nodes);
const byId = {}; nodes.forEach(n => { byId[n.id] = n; });
console.log(JSON.stringify({
  ok: ok,
  deterministic: Object.keys(snap1).every(id => snap1[id][0] === byId[id].x && snap1[id][1] === byId[id].y),
  integers: nodes.every(n => Number.isInteger(n.x) && Number.isInteger(n.y)),
  pinned: nodes.every(n => n.fixed && n.fixed.x === true && n.fixed.y === true),
  laneOrder: byId['h-1'].x < byId['f-1'].x && byId['f-1'].x < byId['q-1'].x && byId['q-1'].x < byId['run-1'].x,
  bandOrder: byId['h-1'].y < byId['h-2'].y,
  undatedLast: byId['q-1'].y > byId['h-2'].y,
  lanes: orderedLayout.lanes
}));
""")
    assert probe["ok"] is True
    assert probe["deterministic"] is True
    assert probe["integers"] is True
    assert probe["pinned"] is True
    assert probe["laneOrder"] is True
    assert probe["bandOrder"] is True
    assert probe["undatedLast"] is True
    assert probe["lanes"] == ["hypothesis", "finding", "question", "run"]


def test_entry_points_set_the_whole_view_state(tmp_path):
    probe = _probe(tmp_path, _NODES_JS + r"""
allNodes = mkNodes();
buildIndexes();
allEdges = [
  { id: 'e0', from: 'f-1', to: 'h-1', relType: 'corrects', relKind: 'epistemic', asserted: null, data: {} },
  { id: 'e1', from: 'q-1', to: 'run-1', relType: 'blocked-by', relKind: 'associative', asserted: null, data: {} }
];
indexOverlay = {
  open_threads: [{ claim: 'q-1', verdict: 'still-blocked' }],
  blockers: [{ key: 'run-1', label: 'Run one', gates: [{ claim: 'q-1' }] }]
};
buildEntryPoints();
const changedSet = Object.keys(entryPointIds.changed || {}).sort();
const openSet = Object.keys(entryPointIds.open || {}).sort();
const blockedSet = Object.keys(entryPointIds.blocked || {}).sort();
activeTypes = { hypothesis: true, finding: true, question: true, run: true };
activeStatuses = { supported: true };
activeReadiness = {};
applyEntryPoint('claims');
const claimsTypes = Object.assign({}, activeTypes);
applyEntryPoint('questions');
const questionsTypes = Object.assign({}, activeTypes);
applyEntryPoint('changed');
const changedFocus = Object.keys(focusedNodeIds || {}).sort();
toggleTypeChip('run');
const released = activeEntryPoint;
indexOverlay = null;
buildEntryPoints();
console.log(JSON.stringify({
  changedSet: changedSet, openSet: openSet, blockedSet: blockedSet,
  claimsTypes: claimsTypes, questionsTypes: questionsTypes,
  changedFocus: changedFocus, released: released,
  noOverlayOpen: entryPointIds.open,
  noOverlayBlocked: Object.keys(entryPointIds.blocked || {}).sort(),
  noOverlayOpenChipHidden: document.getElementById('entry-open').classList.contains('mode-hidden')
}));
""")
    assert probe["changedSet"] == ["f-1", "h-1"]
    assert probe["openSet"] == ["q-1"]
    assert probe["blockedSet"] == ["q-1", "run-1"]
    assert probe["claimsTypes"] == {"hypothesis": True, "finding": True, "question": True, "run": False}
    assert probe["questionsTypes"] == {"hypothesis": False, "finding": False, "question": True, "run": False}
    assert probe["changedFocus"] == ["f-1", "h-1"]
    assert probe["released"] == "everything"
    assert probe["noOverlayOpen"] is None
    assert probe["noOverlayBlocked"] == ["q-1", "run-1"]
    assert probe["noOverlayOpenChipHidden"] is True


def test_threads_model_hubs_and_readiness(tmp_path):
    probe = _probe(tmp_path, _NODES_JS + r"""
allNodes = mkNodes();
const known = {}; allNodes.forEach(n => { known[n.id] = true; });
buildThreadsModel({
  blockers: [
    { key: 'ext-task-9', label: 'External task 9', gate_count: 2, gates: [{ claim: 'q-1' }, { claim: 'f-1' }], resolution: { holds: true } },
    { key: 'run-1', label: 'Run one', gates: [{ claim: 'h-1' }], resolution: { holds: false } }
  ],
  open_threads: [
    { claim: 'q-1', verdict: 'still-blocked' },
    { claim: 'h-1', verdict: 'cannot-determine' },
    { claim: 'f-2', verdict: 'needs-compute' }
  ],
  answered_but_unrecorded: [{ claim: 'f-1', quoted_result: [{ script: 'check.py', lines: ['RESULT 42'] }] }],
  frontier: [{ claim: 'h-2' }],
  low_hanging_fruit: [{ claim: 'f-1', rank: 1 }, { claim: 'q-1', rank: 2 }]
}, known);
const readiness = {
  q1: readinessOf({ id: 'q-1' }), h1: readinessOf({ id: 'h-1' }),
  f1: readinessOf({ id: 'f-1' }), f2: readinessOf({ id: 'f-2' }),
  h2: readinessOf({ id: 'h-2' }), absent: readinessOf({ id: 'nope' })
};
const hubs = threadsHubs.map(h => h.nodeId);
allNodes = allNodes.concat(createThreadsHubNodes());
buildIndexes();
const hubEdges = createThreadsHubEdges().map(e => e.from + '>' + e.to).sort();
console.log(JSON.stringify({
  readiness: readiness, hubs: hubs, hubEdges: hubEdges,
  fruit: threadsFruit.map(f => f.claim)
}));
""")
    assert probe["readiness"] == {
        "q1": "blocked", "h1": "unblocked", "f1": "answered-unrecorded",
        "f2": "needs-compute", "h2": "frontier", "absent": "neutral",
    }
    assert probe["hubs"] == ["threads-blocker-ext-task-9"]
    assert probe["hubEdges"] == [
        "threads-blocker-ext-task-9>f-1", "threads-blocker-ext-task-9>q-1"]
    assert probe["fruit"] == ["f-1", "q-1"]


def test_explore_releases_and_back_restores_exact_coordinates(tmp_path):
    probe = _probe(tmp_path, _NODES_JS + r"""
renderMode = 'evidence'; currentGraphKey = 'evidence';
allNodes = mkNodes();
buildIndexes();
orderedLayoutActive = applyOrderedLayout(allNodes);
exploreMode = false;
const grid = {}; allNodes.forEach(n => { grid[n.id] = [n.x, n.y]; });
nodesDataSet = new vis.DataSet(allNodes.map(n => ({ id: n.id, x: n.x, y: n.y, fixed: n.fixed })));
edgesDataSet = new vis.DataSet([]);
allEdges = [];
network = {
  setOptions: function () {}, fit: function () {}, once: function () {},
  stabilize: function () {}, startSimulation: function () {}, stopSimulation: function () {},
  redraw: function () {}, getScale: function () { return 0.9; },
  getViewPosition: function () { return { x: 0, y: 0 }; },
  getPositions: function () { const o = {}; allNodes.forEach(n => { o[n.id] = { x: n.x, y: n.y }; }); return o; },
  canvasToDOM: function (p) { return { x: p.x, y: p.y }; }, moveTo: function () {}
};
activeTypes = { hypothesis: true, finding: true, question: true, run: true };
activeStatuses = { supported: true };
toggleExplore();
const afterExplore = { mode: exploreMode, view: currentView(), fixed: nodesDataSet.rows['h-1'].fixed,
  button: document.getElementById('btn-explore').textContent };
allNodes.forEach(n => { n.x = 12345; n.y = -54321; });
toggleExplore();
console.log(JSON.stringify({
  afterExplore: afterExplore,
  backMode: exploreMode,
  exact: nodesDataSet.rows['h-1'].x === grid['h-1'][0] && nodesDataSet.rows['h-1'].y === grid['h-1'][1],
  repinned: nodesDataSet.rows['h-1'].fixed,
  buttonBack: document.getElementById('btn-explore').textContent
}));
""")
    assert probe["afterExplore"] == {
        "mode": True, "view": "network", "fixed": False, "button": "Back to the index"}
    assert probe["backMode"] is False
    assert probe["exact"] is True
    assert probe["repinned"] == {"x": True, "y": True}
    assert probe["buttonBack"] == "Explore"


def test_search_status_reports_x_of_y(tmp_path):
    probe = _probe(tmp_path, r"""
allNodes = [{ id: 'a' }, { id: 'b' }];
nodesDataSet = new vis.DataSet([{ id: 'a' }, { id: 'b', hidden: true }]);
activeEntryPoint = 'claims';
updateSearchStatus(1);
const plain = document.getElementById('search-status').textContent;
searchTerm = 'signal';
updateSearchStatus(1);
console.log(JSON.stringify({
  plain: plain,
  searched: document.getElementById('search-status').textContent,
  docRefHit: nodeMatchesSearch({ id: 'x', label: 'X', status: null, entityType: 'finding', data: { doc_ref: 'docs/signal.md' } })
}));
""")
    assert probe["plain"].startswith("1 of 2 nodes")
    assert "the claims" in probe["plain"]
    assert probe["searched"].startswith("1 of 2 match")
    assert probe["docRefHit"] is True
