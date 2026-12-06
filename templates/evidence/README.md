# Evidence Template

Knowledge graph optimized for mapping **research evidence**: claims whose status
changes over time, connected by signed epistemic edges.

Where the `research` template maps what a literature says, this template maps what
you currently believe, why, and when that changed. A claim is not a static node - it
is asserted on a date, tested by runs, supported or refuted by results, sometimes
qualified, corrected, superseded or retired. The graph keeps that history so it can
be replayed.

## Entities

### Claims (Primary)
Hypotheses, findings, concepts and questions - the things that can be true, false, or
not yet known.

**Types:**
- `hypothesis` - a claim you intend to test
- `finding` - a claim a run has produced
- `concept` - a construct the other claims are stated in terms of
- `question` - something the record explicitly leaves open

The four are not interchangeable, and the boundary that matters most in practice is
`question` vs the other two active types:

| Type | Asserts something? | Answer expected from | Typical status |
|---|---|---|---|
| `hypothesis` | Yes - a testable proposition | a run that tests it | `untested`, then `supported`, `refuted`, and so on |
| `finding` | Yes - a result already in hand | already answered | `supported`, `qualified`, `corrected` |
| `concept` | No - it is vocabulary | nothing; it is not a question | `open` (i.e. no epistemic status) |
| `question` | No - it *asks* | new work, named by `blocks` / `blocked-by` | `open` while it stands |

A question is not a hypothesis with a question mark on it. "Does the landscape depend
on where the loop is cut?" is a question; "the landscape does not depend on where the
loop is cut" is a hypothesis. If you can state a verdict that would settle it, and you
have committed to a direction, it is a hypothesis. If the record only says the matter
is unsettled, pending, blocked or not attempted, it is a question.

Only emit a question the source actually leaves open, and quote the sentence that
leaves it open in the `description`. A question node you invented is worse than no
question node: it makes fabricated work look like recorded work.

**Fields:**
- `id`: Unique identifier, kebab-case (e.g. `f9-signal-period-2`, `h-fingerprint`, `concept-limit-cycle`, `q-gate-cadence`)
- `label`: Short display name (e.g. `F9: The reference signal is a period-2 limit cycle`)
- `type`: hypothesis | finding | concept | question
- `status`: Where the claim stands now (see below)
- `description`: 1-3 sentences of plain prose
- `phase`: Phase id from `metadata.phases` (e.g. `phase-5`)
- `asserted`: ISO date the claim was first made - optional but strongly preferred
- `retired`: ISO date the claim stopped standing, or `null`
- `doc_ref`: Repo-relative path + anchor (e.g. `docs/FINDINGS.md#f9-signal-period-2`)
- `evidence`: Array of run ids bearing on the claim

### Runs (Contributors)
The experiments and models that generate evidence.

**Types:** `run` | `model` | `null-model`

**Fields:**
- `id`: Unique identifier (e.g. `run-05-gated-resweep`, `model-small-a`)
- `label`: Display name
- `type`: run | model | null-model
- `description`: What the run did / what the model is
- `script`: Repo-relative path to the notebook or script (runs only)
- `output_dir`: Repo-relative path to the run's outputs (runs only)
- `n`: Sample description (e.g. `125 prompts, <=1000 iters`)
- `date`: ISO date the run happened

A `null-model` is a deliberate control - the thing that must *fail* for a claim to
mean anything. Keep it in the graph; a refutation by a null model is a result.

### Sources (Sources)
Docs, artefacts and prior work - where the evidence is written down.

**Types:** `doc` | `artefact` | `prior-work`

**Fields:**
- `id`: Unique identifier (e.g. `doc-findings`, `art-convergence-matrix-small`, `prior-radford-2019`)
- `title`: Display title
- `type`: doc | artefact | prior-work
- `path`: Repo-relative path or URL
- `description`: Optional one-liner

## Status vocabulary

Every claim carries exactly one status. These are the canonical values and colours -
use these exact hex values everywhere (they are also in `config.yaml` under
`visualization.status_colors`):

| Status          | Colour    | Means                                                                |
|-----------------|-----------|----------------------------------------------------------------------|
| `supported`     | `#2E7D5B` | Evidence stands behind it and nothing has knocked it down.            |
| `refuted`       | `#B3423F` | A run showed it to be false. The claim stays in the graph.            |
| `not-supported` | `#8F5A57` | Null result - evidence failed to back it, without contradicting it.   |
| `qualified`     | `#B9812F` | True, but only under conditions the original statement did not carry. |
| `retired`       | `#8A8F94` | No longer in play - question closed, or scope moved on.            |
| `corrected`     | `#5B7DB1` | The claim was wrong in detail and has been restated correctly.        |
| `open`          | `#6B4C8A` | Being actively worked; evidence exists but is not decisive.           |
| `untested`      | `#9AA3A8` | Stated, never yet put to a run.                                       |

### Status by claim type

The eight values are shared, but each type uses a slice of them, and `open` means
different things on either side of the `question` line:

| Type | Statuses it uses | Note |
|---|---|---|
| `hypothesis` | `untested`, `supported`, `refuted`, `not-supported`, `qualified`, `corrected`, `retired` | Moves as evidence lands. |
| `finding` | `supported`, `qualified`, `corrected`, `retired`, `refuted` | A finding starts life supported by its own run. |
| `concept` | `open` (default), `corrected`, `retired`, `untested` | `open` on a concept is *no epistemic status*, not open work. |
| `question` | `open`, `untested`, `retired` | `open` on a question is real open work. |

This is the point of the `question` type. Before it existed, `open` was the default a
concept fell into when nobody had an epistemic verdict to record, so filtering the
graph to `status = open` returned a pile of vocabulary and no work. `type = question
AND status = open` is the query that returns work; `open` finally means something for a
claim that is not a concept.

**A question that has been answered is not given an "answered" status.** It takes
`retired` plus a `retired` date, and the *answer* arrives as an edge: the finding (or
hypothesis) that settled it draws `retires` - or `supersedes`, if it replaces the
question with a sharper one - at the question. That way the answer is a first-class
node you can follow, and the question keeps its place on the timeline: scrub back to
before the answer and it is open again. A status value meaning "answered" would throw
away which result did the answering.

`untested` on a question is the narrow case where a protocol exists and nobody has run
it. If there is no protocol, the question is simply `open`.

`not-supported` is the null-result slot, and it is deliberately narrow: `refuted` means
the evidence points the other way, `qualified` means the claim survives in a narrowed or
mixed form, and `not-supported` means neither happened - the run simply failed to back
the claim. Use it when a disposition reads "not supported at pilot confidence"; do not
launder a null result into `qualified`, which would put it in the same bucket as genuine
partial support.

Falsified claims are never deleted. Deleting a refuted claim erases the evidence
that refuted it, and next year someone re-asserts it.

## Epistemic edge vocabulary

Edges are grouped by whether they carry epistemic force.

### Epistemic (signed - these change what you believe)
| Edge         | Style                    | Use for                                                     |
|--------------|--------------------------|-------------------------------------------------------------|
| `supports`   | solid `#2E7D5B`, arrow   | Run/finding raises confidence in the target claim.          |
| `refutes`    | dashed `#B3423F`, arrow  | Run/finding shows the target claim is false.                |
| `qualifies`  | dashed `#B9812F`, arrow  | Narrows the target's scope without killing it.              |
| `corrects`   | dotted `#5B7DB1`, arrow  | Fixes a wrong detail in the target.                         |
| `retires`    | dotted `#8A8F94`, arrow  | Takes the target out of play.                               |
| `supersedes` | dotted `#5B7DB1`, arrow  | A newer claim replaces an older one wholesale.              |
| `tests`      | solid `#6B4C8A`, arrow   | A run addresses a claim - direction of result not yet given.|

### Structural (neutral plumbing)
`produced-by`, `run-on`, `evidenced-by`, `documented-in` - thin solid `#C7CDD1`,
arrow. These connect claims to the runs, models, artefacts and docs behind them.
They say *where it came from*, not *whether it is true*.

### Associative (soft links)
- `analogous-to`, `breaks-down-at` - dashed `#5B7DB1`, no arrow (symmetric)
- `builds-on`, `cites`, `relates-to` - thin solid `#B0B7BC`, arrow
- `blocks`, `blocked-by` - dashed `#A8477A`, arrow (dependency between open work)

| Edge         | Direction                  | Use for                                                       |
|--------------|----------------------------|---------------------------------------------------------------|
| `blocks`     | blocker to gated thing     | "no cross-model coherence claim until a matched null exists"  |
| `blocked-by` | gated thing to blocker     | "the other 33 prompts remain blocked on the prompt library"   |

These two are the same relation read from opposite ends. Draw **one** edge per pair,
in whichever direction the source states it, and quote the source in the description -
drawing both directions doubles the graph's dependency count and makes a single stated
blocker look like two.

`blocks` / `blocked-by` are deliberately associative, not epistemic: a blocker changes
nothing about whether a claim is true, only about whether it can be settled yet. They
are what makes a shared blocker visible - two questions pointing `blocked-by` at the
same artefact are one unblocking away from both moving, which is invisible when the
same sentence is merely repeated in two prose descriptions.

Every relationship needs a real `description` saying **why** it holds. `weight`
(1-10, default 3) drives edge thickness where the viewer supports it, and `asserted`
(ISO date) drives the timeline scrubber.

## Timeline fields

The graph is replayable because three things carry dates:

- `claims[].asserted` - when the claim entered the graph
- `claims[].retired` - when it left (or `null` if it still stands)
- `relationships[].asserted` - when the edge was drawn, i.e. when the evidence landed

Plus `metadata.phases`, an ordered list of chapters used to label the scrubber:

```json
"phases": [
  {"id": "phase-0", "label": "Phase 0: Inspiration", "start": "2026-03-01"},
  {"id": "phase-5", "label": "Phase 5: Gated re-sweep", "start": "2026-06-14"}
]
```

Each claim's `phase` points at one of these ids. Setting the scrubber to a date
means: show only claims asserted on or before that date and not yet retired, and only
edges asserted on or before it. That reconstructs what you believed then, rather than
what you believe now.

## Node shapes

`hypothesis` diamond, `finding` dot, `concept` hexagon, `question` circle, `run`
square, `model` triangle, `null-model` triangleDown, `doc` box, `artefact` ellipse,
`prior-work` star. Also in `config.yaml` under `visualization.node_shapes`.

`question` is a `circle` (label drawn inside) rather than a `dot` (label drawn
alongside), so an open question does not read as another finding at a glance. Its
type colour is `#A8477A`.

## Workflow

### 1. Initialize
```powershell
python init.py
```
Creates `_data/entities.json`, `_data/visual_config.json`, `docs/` and `output/`.

### 2. State the hypothesis before you run anything
```python
from core.graph_manager import GraphManager

gm = GraphManager('config.yaml')

gm.add_entity('primary', {
    'id': 'h-fingerprint',
    'label': 'H: Each model has a stable convergence fingerprint',
    'type': 'hypothesis',
    'status': 'untested',
    'description': 'Iterated self-prompting converges to a signature attractor '
                   'that is stable across seeds for a given model.',
    'phase': 'phase-0',
    'asserted': '2026-03-01',
    'retired': None
})
gm.save()
```

### 3. Record the run, then the result
```python
gm.add_entity('contributors', {
    'id': 'run-05-gated-resweep',
    'label': 'Run 05: gated re-sweep',
    'type': 'run',
    'description': 'Re-runs the full prompt set with the convergence gate enabled.',
    'script': 'notebooks/05_gated_resweep.ipynb',
    'output_dir': 'output/run-05',
    'n': '125 prompts, <=1000 iters',
    'date': '2026-06-14'
})

gm.add_entity('sources', {
    'id': 'art-convergence-matrix-small',
    'title': 'Convergence matrix (small models)',
    'type': 'artefact',
    'path': 'output/run-05/convergence_matrix_small.png',
    'description': 'Per-model convergence rates from run 05.'
})

gm.add_entity('primary', {
    'id': 'f9-signal-period-2',
    'label': 'F9: The reference signal is a period-2 limit cycle',
    'type': 'finding',
    'status': 'supported',
    'description': 'The "reference" attractor is not a fixed point; it alternates '
                   'between two states with period 2.',
    'phase': 'phase-5',
    'asserted': '2026-06-14',
    'retired': None,
    'doc_ref': 'docs/FINDINGS.md#f9-signal-period-2',
    'evidence': ['run-05-gated-resweep']
})
```

### 4. Wire it up - every edge says why
```python
gm.add_relationship('run-05-gated-resweep', 'h-fingerprint', 'tests',
    'Run 05 sweeps all 5 models over the same prompt set to see whether '
    'each model lands on a consistent attractor.')

gm.add_relationship('f9-signal-period-2', 'h-fingerprint', 'qualifies',
    'The fingerprint is stable, but it is a 2-cycle rather than a fixed point, '
    'so "signature attractor" needs restating as "signature orbit".')

gm.add_relationship('f9-signal-period-2', 'run-05-gated-resweep', 'produced-by',
    'F9 was read off the gated re-sweep convergence traces.')

gm.add_relationship('f9-signal-period-2', 'art-convergence-matrix-small', 'evidenced-by',
    'The period-2 alternation is visible in the small-model convergence matrix.')

gm.update_entity('primary', 'h-fingerprint', {'status': 'qualified'})
gm.save()
```

### 4b. Record what the run left open

A run almost always closes one thing and leaves another. Do not let that second half
live only in a sentence inside a finding's `description`, where nothing can find it.

```python
gm.add_entity('primary', {
    'id': 'q-other-33-prompts',
    'label': 'Q: Do the other 33 reference prompts share the flip axis?',
    'type': 'question',
    'status': 'open',
    'description': 'FINDINGS F10 leaves this open in as many words: "Open: whether '
                   'all 34 reference signal prompts share this flip axis (blocked on the '
                   'prompt-library restoration, issue #9)."',
    'phase': 'phase-5',
    'asserted': '2026-07-19',
    'retired': None,
    'doc_ref': 'docs/FINDINGS.md#f10-anatomy-of-the-period-2-cycle'
})

gm.add_relationship('q-other-33-prompts', 'q-prompt-library', 'blocked-by',
    'F10 states the block in the source\'s own words: "blocked on the '
    'prompt-library restoration, issue #9".')

gm.add_relationship('q-other-33-prompts', 'f10-cycle-anatomy', 'relates-to',
    'The question is raised by F10 and is about the axis F10 measured.')
```

Three rules keep this honest:

1. The `description` carries the quote that leaves it open. If you cannot quote it,
   the record does not leave it open and there is no node to add.
2. `doc_ref` points at the passage the quote came from.
3. It is wired to something: `relates-to` the claim it came out of, and
   `blocks` / `blocked-by` whatever it gates or is gated by. A question with no
   edges is a note, not a graph node.

When the question is answered, do not edit the question's text. Add the finding, draw
`retires` from the finding to the question, and set the question's `status` to
`retired` with a date. The question keeps saying what was asked; the edge says what
answered it.

Note the pattern: the finding **qualifies** the hypothesis, and the hypothesis'
`status` moves `untested` to `qualified`. The edge records the event; the status records
the current state. Both are needed - the edge alone cannot be read at a glance, and
the status alone loses the history.

### 5. Visualize
```powershell
python server.py
```
Opens the interactive viewer at http://localhost:8000/viewer.html

For the viewer plus the Gemini chat assistant:
```powershell
python start_server.py
```

#### Viewer controls

The viewer opens as an ordered index, not as a physics cloud. Every node is
placed by a pure function of the data and pinned, so two loads put every node
on the same coordinates and nothing moves while you read. Entity type runs
across the canvas in lanes. Assertion date runs down it in bands, earliest at
the top and undated last. Inside one type and date cell, nodes are sorted by
id. Lane and date headings sit over the canvas, and the legend carries an
Arrangement note that says the same thing in words. On arrival the index shows
the four claim types. Runs, models, documents, artefacts and prior work are
one chip click away.

The Layout group in the chip bar switches between the two readings of the same
graph. Index is the ordered grid. Network is the force-directed view with
physics running and nothing pinned. The Explore button does the same job as
the Network chip, and its label becomes Back to the index while physics is
running. Going back recomputes the grid from the data, so the exact same
coordinates return. Switching between the Evidence and Threads views restores
the same arrangement as well, because Threads uses the same ordered arrival
and sets no layout of its own.

Search is the largest control on the page. It matches labels, ids, description
text and paths, including doc_ref values. The line under the search box always
says how much of the graph is on screen, in the form X of Y nodes, and names
the entry point or search term that produced the current view.

The Index chip row is the contents page. Each entry sets the whole state of
the graph, including chips, focus and the timeline cursor, and opens at the
present end of the timeline.

| Chip | What it shows |
|---|---|
| by claim | The arrival state: the four claim types, all statuses |
| by question | Question nodes only |
| what's open | Open threads listed in `_data/threads.json` |
| what changed | Both ends of every `corrects`, `retires` and `supersedes` edge |
| what's blocked | Blocked claims and the blockers gating them |
| everything | Every node, every chip on |

The open entry reads `_data/threads.json`. The changed entry reads edges the
graph already carries. The blocked entry uses both the report file and any
`blocks` or `blocked-by` edges, so it still works when the report file is
missing. An entry with nothing behind it is hidden. A manual chip click or a
search replaces the entry point that set the view, and the line under the
search box says so.

The timeline scrubber sits in the chip bar with the other filters. All of its
behaviour is unchanged: play and pause, the space bar shortcut, phase labels,
and retired shading at the cursor date. The bottom edge of the window belongs
to the graph.

On a wide screen everything is on the surface: search, the view selector, the
*Colour by* selector, *Show All* / *Reset View* / *Refresh Data* / *Chat with
AI*, the layout, index, status and type chip rows, the timeline, the
breadcrumb, and the legend over the canvas.

Below 769px (phones) the same controls are still all there, just folded up so the
graph gets the screen:

| Control | Where it goes |
|---|---|
| Search | stays in the header |
| Layout, Index, status and type chips, timeline | behind the **Filters** button; the panel overlays the graph |
| Legend | behind the **Legend** button; overlays the graph, closed by default |
| Colour by, Show All, Reset View, Refresh Data, Chat with AI | behind the **⋮** overflow button |
| Network / Index switch | also floats on the canvas, so it stays reachable with Filters shut |
| Breadcrumb | hidden until you have actually walked a path |
| Node details | a bottom sheet with its own scroll and a close (×) button |

On a phone the ordered grid is transposed, with type running down and date
running across, and node captions are not drawn. Text arrives through search,
which re-frames on the matches, and through tapping a node. The **Filters**
button reads `Filters (12 of 17)` whenever any chip is off, so a shut panel
can never be the unexplained reason nodes are missing. One overlay is open at
a time; `Esc`, a tap on bare canvas, or opening a node closes them. All three
toggles are real buttons with `aria-expanded`, so they work from the keyboard.

#### Threads view

The view selector in the header offers a second reading called Threads. It
draws the same nodes and edges, coloured by readiness instead of status.
Readiness answers a different question: not whether a claim stands, but
whether work on it can move and what that would cost. The classes come from an
optional file at `_data/threads.json`. The viewer classifies nothing on its
own. It renders what the file says, including the file wording as the
justification in the details panel.

| Class | Means |
|---|---|
| `answered-unrecorded` | The evidence is already on disk and the record has not caught up |
| `unblocked` | Was blocked, and the blocker no longer holds |
| `answerable-from-disk` | Inputs are committed and the answer has not been extracted yet |
| `needs-compute` | Open, and answering it takes a fresh run |
| `blocked` | A named blocker still holds, or cannot be settled from the files |
| `frontier` | Nothing downstream builds on it yet |
| `undeveloped` | Introduced and dropped, with little or no epistemic connection |

Nodes the file does not mention stay visible in a neutral colour at reduced
strength. Threads swaps the status chip row for a readiness chip row and keeps
the type chips. It has no timeline and no Colour by control, because readiness
is a statement about the present and colour is the point of the view.

`blocks` and `blocked-by` edges are drawn thick and dashed in this view. A
blocker named in the report that has no node of its own in the graph, such as
an external task or a missing input, is drawn as a synthesised hub node sized
by how many claims it gates, with an edge to each gated claim. A ranked list
at the top right carries the report `low_hanging_fruit` entries in the report
order, cheapest first. Clicking an entry opens that node and narrows the graph
to it and its neighbours. On a phone the same list appears inside the Legend
panel. Reset View clears the focus.

If `_data/threads.json` is missing or unreadable, Threads still draws. Every
node is neutral, the legend says no report was loaded, and the console carries
one warning rather than an error. The evidence view is unaffected either way,
apart from the entry points that depend on the file, which are hidden.

A minimal report file has this shape. Every section is optional, and claim
references may be plain id strings or objects with a `claim` field.

```json
{
  "metadata": {"title": "Open threads", "generator": "project report builder"},
  "open_threads": [
    {"claim": "q-example", "verdict": "still-blocked", "reason": "Waiting on a rerun slot."}
  ],
  "blockers": [
    {"key": "ext-task-1", "label": "External task 1",
     "gates": [{"claim": "q-example", "quotes": ["blocked on the external task"]}]}
  ],
  "low_hanging_fruit": [
    {"claim": "q-example", "rank": 1, "tier_name": "schedule", "cheap": true}
  ]
}
```

Accepted verdict values on open thread entries are `answered-on-disk`,
`newly-unblocked`, `answerable-from-disk`, `needs-compute`, `still-blocked`
and `cannot-determine`. An entry may also carry a readiness class directly in
a `readiness` field. The file may also carry `answered_but_unrecorded`,
`frontier`, `undeveloped`, `execution_ledger`, `counts` and `unreferenced`
sections. The viewer reads each one when present and ignores it when absent.

#### Checking a graph from the command line

Two standard library tools ship in `core/` for use in scripts and in CI. Run
them from the repository root.

The validator checks one graph file and prints one readable line per problem.

```powershell
python -m core.validate_evidence _data/entities.json --root . --threads _data/threads.json
```

It checks that ids are unique, that every edge endpoint and evidence entry
resolves, that claim, run and source types and every status value come from
the vocabularies in this readme, that each claim status is allowed for its
claim type, that edge types are in the vocabulary, that edge descriptions are
non-empty plain text, and that dates are ISO dates. With `--root` it also
checks that local `doc_ref`, `path`, `script` and `output_dir` values exist
under that directory, rejects paths that escape it, and verifies a `sha256`
field, when present, against the first referenced file. With `--threads` it
checks that every claim reference in the report file resolves and that verdict
and readiness values are known. A valid graph prints a VALID summary line and
exits 0. Problems exit 1. An unreadable file exits 2.

The query tool answers questions about one graph file without opening the
viewer.

```powershell
python -m core.graph_query _data/entities.json summary
python -m core.graph_query _data/entities.json node h-example
python -m core.graph_query _data/entities.json search "search words"
python -m core.graph_query _data/entities.json trail h-example --depth 3 --direction both --family all
python -m core.graph_query _data/entities.json --threads _data/threads.json slice blocked
```

`summary` counts nodes and edges by type, status and family. `node` shows one
node with its incoming and outgoing edges. `search` matches labels, ids,
descriptions and paths. `trail` walks recorded edges from one node. Depth
defaults to 3. Direction is `in`, `out` or `both`. Family is `epistemic`,
`structural` or `all`. The walk is safe on cyclic graphs, and every edge is
printed with its description and document references. A trail lists only
recorded edges. The output says so in a closing note, because a missing edge
is never proof that no dependency exists outside the graph. `slice` lists one
named subset: `claims`, `questions`, `open`, `changed` or `blocked`. The last
three mean the same thing as the matching entry chips in the viewer. Add
`--json` in any position for machine-readable output. An unknown node id
exits 1. An unreadable file exits 2.

## Worked example: how a claim moves

```
2026-03-01  h-fingerprint            untested   (stated, no runs yet)
2026-04-02  run-02-baseline  --tests-->        h-fingerprint  ->  open
2026-05-10  f4-seed-variance --supports-->     h-fingerprint  ->  supported
2026-06-14  f9-signal-period-2 --qualifies-->  h-fingerprint  ->  qualified
2026-07-01  null-shuffled-prompts --refutes--> f4-seed-variance -> refuted
                                    ...which leaves h-fingerprint qualified,
                                    now resting on F9 alone.
```

Drag the scrubber to 2026-05-11 and the graph shows a green `supported` hypothesis
with one supporting finding. Drag it to today and the same hypothesis is amber, its
original support struck through by a null model. Nothing was deleted; the picture
changed because the dates changed.

## Gemini AI Integration (Optional)

To enable AI chat with graph context:

1. Copy `gemini_config.template.json` to `gemini_config.json` and add your API key
   from https://makersuite.google.com/app/apikey (the file is git-ignored).

2. Update `config.yaml`:
```yaml
gemini_context:
  enabled: true
```

3. Run `python start_server.py`. The assistant gets:
   - The whole evidence graph (claims, runs, sources, relationships)
   - Per-claim context: the claim record, its edges, its runs, and the file its
     `doc_ref` points at
   - Instructions to cite run ids and doc_refs, to respect edge direction, and to
     say "not recorded in the graph" rather than guess

## Tips

- Use consistent ID format: `lowercase-with-hyphens`. Prefixes help: `h-` hypothesis,
  `f9-` numbered finding, `concept-`, `q-` question, `run-`, `model-`, `null-`, `doc-`,
  `art-`, `prior-`.
- Filter `type = question AND status = open` to get the work queue. Filtering on
  `status = open` alone will hand you every concept that never got a verdict.
- Never invent a question to fill a gap you noticed. Extract questions the way you
  extract findings: from the text, with the sentence quoted. A graph of real answers
  and imagined questions is worse than one with no questions in it.
- Set `asserted` on every claim and every epistemic edge, or the timeline is dead.
- Never delete a refuted claim - set `status: refuted` and draw the `refutes` edge.
- Use `retires` + `retired` date for questions that closed; use `supersedes` when a
  newer claim replaces an older one wholesale.
- `tests` before you know the answer; `supports` / `refutes` once you do. Keeping both
  edges shows what was attempted, not just what worked.
- Point `doc_ref` at a real anchor in a real file. If it does not resolve, the claim
  is not traceable and should not be marked supported.
- Prefer many small claims over one big one - a claim that can only be half-refuted is
  two claims.
