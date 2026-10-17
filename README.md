# Control-contract gate

A gate in front of an action-conditioned world-model run. It decides which gameplay logs are allowed to share a training shard. It does not train the model.

The corpus is the Pearce deathmatch metadata ([TeaPearce/CounterStrike_Deathmatch](https://huggingface.co/datasets/TeaPearce/CounterStrike_Deathmatch)): the scraped Dust II set DIAMOND trained on, the expert Dust II capture, and the expert captures on Mirage, Inferno, Nuke, and the aim map. 5,348,933 frames, 92.9 hours, at 16 fps. The files are pose and keys. There are no pixels in this pass.

## Commands

```bash
python -m aintropy_curate benchmark
python -m aintropy_curate explain
```

`make curate-benchmark` and `make curate-explain` run the same steps.

`benchmark` reads `data/csgo-deathmatch/dataset_metadata.zip`, caches the columns in `data/csgo-deathmatch/frames.npz`, and writes `results/curate_benchmark.json` and the train shard to `results/curate_shard.jsonl`. The zip parse is about a minute. The cached measure is 0.73 seconds.

## What a window is

A window is 64 frames with stride 32, the shape in Appendix B of the Kuration paper. It does not cross a recording, and it does not cross a missing frame index. At 16 fps a window is 4 seconds.

Three labels, applied in this order:

- **Null.** At least half the frames have no live player (`gsi_health == 0` or `found_active` is false).
- **Blocked.** A run of at least 4 frames of pure W, player alive, forward speed under a quarter of that source's unobstructed hold speed. Forward speed is horizontal velocity projected on the facing direction.
- **Free.** At least 4 frames of W whose mean forward speed clears half the unobstructed speed.

Anything else is `other` (strafe, idle, a tap). The unobstructed speed is the median of the upper half of pure-W holds that last at least half a second. A source with fewer than 30 such holds is not scored.

The pool cuts are the gaps the Kuration paper measured between its two Counter-Strike corpora, fixed before this run. Two scored sources share a shard when their W magnitudes differ by at most 1.4×, their backward/forward ratios are not on opposite sides of 0.50 and 0.70, and their post-release decays are not on opposite sides of 0.85 and 1.05. The reference is expert Dust II. One recording in five is the test file (`file_id % 5 == 0`).

## Why the scraped labels are refused

Pearce's `dm_infer_actions.py` writes WASD on the scraped capture from the velocity direction. Expert captures log `tp_wasd` from the keyboard. The gate scores a contract only when every frame in the source has that log.

On frames that are moving and carry one direction, the labeled direction matches the velocity bucket on 0.961 of scraped frames (3,757,287 frames, 95% interval 0.9606 to 0.9612) and on 0.748 of expert Dust II frames (64,092 frames, interval 0.742 to 0.754). The scraped number is the labeler agreeing with the column it was built from.

The same split shows up in the stopped-W rate. A pure-W frame with speed exactly 0 is 0.470 of expert Dust II (interval 0.402 to 0.542) and 0.0002 of the scraped set (interval 0.0002 to 0.0002). The scraped W label is missing on the frames where W did not move the player. An action-state score on that column cannot see a wall.

On a frame where speed fell by more than 70, which is the labeler's own counter-strafe cut, the scraped key is W on 2,465 of 94,128 frames (2.6%) and a diagonal on 48.4%. On expert Dust II the same frame has no direction key on 822 of 1,406 frames (58.5%). The scraped label invents a direction for the stop. The expert log often records that the key was already up.

## Contract

Magnitude is the unobstructed forward speed above, in engine units per second. Symmetry is the same number for pure S, divided by the W number. Decay is the median forward speed over the quarter-second after a free hold is released, divided by the median over the last quarter-second of the hold.

| Source | Hours | Clean | Holds | Magnitude | Symmetry | Decay | Stopped W | Decision |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| scraped Dust II | 88.63 | no | — | — | — | — | 0.0002 | refused, inferred actions |
| expert Dust II | 2.97 | yes | 2,486 | 213.3 | 0.882 | 0.601 | 0.470 | reference |
| expert Inferno | 0.16 | yes | 190 | 215.0 | 0.863 | 0.631 | 0.020 | pooled |
| expert Mirage | 0.15 | yes | 164 | 215.0 | — | 0.601 | 0.019 | pooled |
| expert Nuke | 0.17 | yes | 173 | — | — | — | 1.000 | refused, no motion in the log |
| aim expert | 0.78 | yes | 0 | — | — | — | — | refused, too few holds |

Inferno and Mirage sit within 1% of the Dust II magnitude. All three decays are near 0.60, on the same side of 0.85, so the decay rule does not split them. Mirage has no pure-S hold long enough to score symmetry, and a missing axis does not by itself refuse the source. Nuke logged 4,982 pure-W frames and the velocity column is 0 on every one of them, across 173 holds. Aim logged no W at all. Both stay out: a shard that included Nuke would teach the model that W changes nothing.

The paper's CS:GO corpus accelerated after release (1.12 to 1.26 of the in-hold shift) and its backward response was 0.26 of forward. These clean logs decelerate to 0.60 and the backward response is 0.88 of forward. The quantity here is engine velocity, not the paper's pixel shift, so the two are not a contradiction. They are a reason to score the log you have before mixing it with a number measured on pixels.

## What the window filters keep

The comparison is the 5,058 windows of the three pooled sources. Eight quantile bins of free-window W-shift were fixed on that set. A filter earns a bin when a free window it keeps lands in it.

| System | Kept | Blocked recall | Free recall | Bins |
| --- | ---: | ---: | ---: | ---: |
| Uncurated | 5,058 | 1.000 | 1.000 | 8 |
| Large shift (top quartile of W-shift) | 1,227 | 0.001 | 0.453 | 4 |
| Rare speed (bottom decile) | 2,044 | 0.979 | 0.000 | 0 |
| Collision windows only | 1,838 | 1.000 | 0.000 | 0 |
| Gate | 5,058 | 1.000 | 1.000 | 8 |

Large-shift blocked recall 95% interval: 0 to 0.0018. It keeps 1 of the 1,838 blocked windows. Rare-speed free recall is 0: the bottom decile is the stopped mass, and the running bins are empty. Collision-only is that mass and nothing else.

On this release the gate and the uncurated row are the same keep-set. The null rule never fires: `gsi_health` is never 0 and `found_active` is always true, so the death frames Pearce's own script counted are not in the zip. The gate's decision is the source table. Inside a source whose contract already matches, deleting windows to chase one mode drops the other mode. The stopped-W mass on expert Dust II is 1,834 of 4,572 windows. It is already 36% of the pooled windows, above the 0.10 oversample target, so the blocked weight stays 1. The shard does not invent copies of a class it cannot yet call a wall.

## Shard

The train shard is the gate's keep-set on the train files: 4,016 windows, 168 recordings, effective count 4,016. The test split is 42 recordings. File overlap is 0. A random 20% window split, same seed, puts every held-out window in a recording that also has a train window (leak 1.0). The manifest sha256 is `e087181bd34eee591d3a2e71fdd05bdfff22f1d441c38dbcac4f4e1a07a89e36`.

## SDK

`explain` prints the chain the run corresponds to: `window(64, stride=32)`, a shift per control, `score("aintropy/action-state-consistency")`, a blocked class from the unobstructed curve, the pool, eight bins, equal sampling plus the blocked oversample, a recording split, and a sha256 manifest.

`import kuration` fails. The Drive file linked from the paper returns a Google sign-in page, and the docs page still says private preview. The operators above ran locally, in that order.

Gaps, from that missing wheel:

- `pixel_shift` joins a video. This corpus already logs pose. The published chain has no `state_shift` for that column, so the optical-flow pass would remeasure a quantity the log already stores.
- `score()` compares a press to a baseline the caller supplies. It does not test whether the action column was computed from the velocity it then scores. That test is the whole scraped-versus-expert result above.
- `collision` is described as classifying wall hits. This run has the speed deficit the classifier is fed, and not the wall class. The 0.47 stopped-W rate mixes walls, a sticky key, and a freeze. The shard keeps the mass and names it `blocked`.
- `slam_reconstruct` needs frames. Position is already a column here, and coverage was not the axis that separated these sources.

## Limitations

The shift is engine velocity, not optical flow. A HUD, a muzzle flash, and a viewmodel bob move pixels when the player speed is zero, and the reverse is possible when the camera is still and the player slides. A pixel-shift pass on the expert video is the check this metadata cannot run. The expert video zip is 24 GB and was not pulled.

The blocked class is a speed deficit on pure W. It is not a traced wall. Expert Dust II's stopped-W interval is wide (0.40 to 0.54) because the 190 recordings disagree with each other.

The null rule is implemented and covered by tests. On this zip it has nothing to drop. A release that still contains the death frames would exercise it; this one does not.

Mirage is pooled without a symmetry number. Ten recordings is a thin contract. Nuke's refusal rests on a velocity column that is identically zero, which could be a logging failure rather than a player who never moved. Either reading is a reason to keep it out of the shard.

Per-source counts and the train shard: `results/curate_benchmark.json`, `results/curate_shard.jsonl`.

# Retrieval benchmark

A builder for a retrieval test on a corpus that did not come with one. It writes the queries, the relevant documents, and the scores. It does not train a video embedding model.

The input on this sample is one directory, split by the duration field into three corpora: short, medium, and long. Those are the three datasets. A short clip and an hour-long recording do not share a ranking. Three separate directories can be passed instead, as `NAME=DIR`, each with `qa/test.jsonl` and `subtitles/`.

## Commands

```bash
python -m aintropy_retrieve benchmark
python -m aintropy_retrieve query "How many bridges can be spotted in the video?" --scope whole_video
```

`make retrieve-benchmark` and `make retrieve-query QUERY="How many bridges can be spotted in the video?"` run the same steps.

Three directories instead of the sample:

```bash
python -m aintropy_retrieve benchmark \
  --corpus short=path/to/short \
  --corpus medium=path/to/medium \
  --corpus long=path/to/long
```

`benchmark` writes `results/retrieval_benchmark.json` and the query set to `results/retrieval_queries.jsonl`. `download` fetches questions and subtitles and leaves the videos.

## What a query is

Each Video-MME question is one query. The query string is the question alone. Options are not query terms. The scope is the task-type crosswalk from the intent router, so a frame question searches 8-second windows, a section question searches 30-second windows, and a synopsis or a count searches one document per video. Windows do not overlap. A cue goes to the window that contains its midpoint, so the same sentence is not two hits.

The ranker is BM25, `k1=1.2`, `b=0.75`. That is the sparse baseline video-retrieval codebases report against. It is implemented here so the benchmark does not stand up a second service. IDF was not tuned.

A document is relevant at video level when it is the video the question was written for. A window is relevant when it contains a correct-option word that is not in the question and not in any distractor, and when it contains more correct-option words than any distractor. A question with no such window is left out of hit rate. It is still in the query file. Sixteen videos have no usable speech (missing file, or only `[Music]`), so 222 of 270 questions have a video label and 85 have a moment label.

The reader that stands in for the answering model counts option words in the top 5 texts and picks the option with the most. A tie abstains. It never sees the question. The same reader on the full source transcript is the oracle. The same reader on the question alone is the closed book.

## Diversity

The sample is already 30, 30, and 30 videos. The headline does not then let the largest cell take the average. Inside a corpus each scope counts once. Then each corpus counts once. A cell of 17 questions and a cell of 1 question cast the same vote. The weights on the query file sum to 1.

| Slice | Classes present | Perplexity |
| --- | ---: | ---: |
| Corpus | 3 | 3.00 |
| Scope | 3 | 2.87 |
| Domain | 6 | 5.10 |
| Task type | 12 | 10.16 |
| Sub-category | 28 | 24.10 |

Forty-seven of the 54 corpus-by-scope-by-domain cells are filled. The smallest filled cell has 1 question and the largest has 17. Hard negatives are other videos of the same sub-category, capped at 8, drawn from every corpus. 67.8% of them sit in a different duration corpus than the query. The reported scores search the full index, not the negative list. The list is there so a later embedding model can train on the same set.

## Scores

Standard retrieval scores are hit rate, MRR, recall, and nDCG. Hit rate is the one that should predict an answer, because the reader needs one evidence span, not every mention.

The task-specific scores are answer accuracy and answer regret. Regret is the share of questions the oracle reader gets right and the retrieved text gets wrong. It is 0 when retrieval did not change a correct answer. Lower is better. Closed-book accuracy is 0.020. Oracle accuracy is 0.180. That 0.180 is the ceiling of this reader, not of a captioning model.

Pooled index, one candidate set over all three corpora. Answer accuracy and video hit use the 222 questions that have a transcript. Moment hit uses only the questions that have a relevant document in that index, so the denominators differ and are listed.

| System | Moment hit@5 | n | Video hit@5 | MRR | nDCG@10 | Answer accuracy | Answer regret |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Random | 0.019 | 85 | 0.044 | 0.015 | 0.008 | 0.022 | 0.984 |
| Routed windows | 0.155 | 85 | 0.430 | 0.145 | 0.117 | 0.109 | 0.778 |
| 30 s windows for every query | 0.190 | 93 | 0.382 | 0.157 | 0.123 | 0.112 | 0.778 |
| One document per video | **0.564** | 43 | **0.466** | **0.461** | **0.494** | **0.178** | **0.521** |

The video index ships. The rule was fixed first: lowest answer regret, and a gap under 0.01 is broken by answer accuracy. Regret 0.521 against 0.778 is not a tie. Answer accuracy 95% interval: 0.121 to 0.234. Regret 95% interval: 0.373 to 0.657. The interval is wide because 44 questions are ones the oracle can answer.

Video-index answer accuracy (0.178) sits on the oracle (0.180). Regret is still 0.521. The index is right about as often as the full transcript and wrong on a different half of the questions. Top-5 transcripts from other videos mention the correct option by accident, and they also bury it.

Matthews correlation says which retrieval score actually tracks the reader. On the routed index, moment hit against a correct answer is 0.624 (85 questions). Video hit against a correct answer is 0.143 (222 questions). Finding the video is a weak predictor of the answer. Finding the window is a strong one, and the window is rarely in the top 5.

| Scope | Moment hit@5 | Video hit@5 | Answer accuracy | Moment-hit phi | Questions |
| --- | ---: | ---: | ---: | ---: | ---: |
| frame | 0.122 | 0.467 | 0.037 | 0.798 | 93 |
| section | 0.166 | 0.492 | 0.141 | 0.585 | 121 |
| whole_video | 0.167 | 0.332 | 0.150 | 0.632 | 56 |

Frame questions are where speech is the wrong evidence. The window, when it is found, agrees with the reader (phi 0.798), and the answer accuracy is 0.037. A color or an on-screen number is not in the subtitle often enough for this label.

Latency is the BM25 score, not a model. Median 0.415 ms per question, 95th percentile 1.318 ms, on 9,154 frame windows, 2,774 section windows, and 74 video documents.

## Cross-dataset

Two tests, on purpose.

The first holds out one corpus. The index is that corpus. IDF is fit on the other two. The candidate set does not change, so a gap is term-statistics transfer and nothing else.

| Held out | Native hit@5 | Foreign hit@5 | Native answer accuracy | Foreign answer accuracy |
| --- | ---: | ---: | ---: | ---: |
| short | 0.361 | 0.361 | 0.089 | 0.097 |
| medium | 0.338 | 0.256 | 0.166 | 0.154 |
| long | 0.103 | 0.103 | 0.103 | 0.132 |
| Macro | 0.267 | 0.240 | 0.119 | 0.128 |

Foreign IDF does not break the ranker. Medium is the only hit-rate drop. Video hit@5 is 0.576 native and 0.578 foreign. These numbers are higher than the pooled table because the held-out index is smaller.

The second test is the pooled index, which is the real candidate set. Top-1 video corpus, routed index, 90 questions per row:

| Query corpus | Top-1 short | Top-1 medium | Top-1 long |
| --- | ---: | ---: | ---: |
| short | 13 | 19 | 58 |
| medium | 5 | 27 | 58 |
| long | 7 | 5 | 78 |

Long transcripts contain more of the query words, so they take the first rank from short and medium questions. Video hit@5 on that pooled index is 0.255 for short, 0.431 for medium, and 0.605 for long. "How many bridges can be spotted in the video?" is a short geography question. The first hit is a long news video about the Baltimore bridge collapse. The source video is not in the top 5.

An academic score on short clips would report the short row and miss this. The macro over the three corpora, and the top-1 corpus table, are the check that it did not.

## Limitations

The moment label is option words in a subtitle, not a person marking a span. A visual answer that is never spoken has no moment label, and hit rate does not see it. The reader cannot do the reasoning the questions ask for. Oracle accuracy 0.18 is that ceiling.

Auto captions insert `[Music]`, `foreign`, and duplicated lines. Those cues are dropped when they are the whole line. What remains is still a noisy transcript.

Scope is the task-type crosswalk, not the intent router's prediction. A wrong route is that router's regret, and it is not added again here. The section-for-every-query row is the comparison.

Per-question rows: `results/retrieval_benchmark.json`, `results/retrieval_queries.jsonl`.

# Intelligent chunking

A cutter for one video. It returns time spans. A later component reads those spans, pulls out events and objects, and indexes them. This one does not embed, caption, or search.

The customer's corpus mixes meetings, screen shares, surveillance, sports, concerts, and gameplay. One boundary rule is wrong for all of them: a shot cut splits a rally, and a silence cut ignores a slide change. The cutter takes a class, from the chunk router or from the caller, and runs that class's rule. On this sample the class is the Video-MME silver label, so the numbers below are the cut, not the router.

## Commands

```bash
python -m aintropy_chunker benchmark
python -m aintropy_chunker chunk path/to/video.mp4 --class sports
```

`make chunk-benchmark` and `make chunk VIDEO=path/to/video.mp4 CLASS=sports` run the same steps.

`benchmark` writes `results/chunk_benchmark.json` and the spans to `results/chunks.jsonl`.

## What a chunk is

A chunk is a half-open time span with a kind: `play`, `break`, `speech`, `gap`, `event`, `idle`, `slide`, `package`, `hud`, `phrase`, or `scene`. The span is what gets indexed. The kind tells the indexer whether the span is the thing a question would name (a play, a slide, an event) or the stretch between those things.

Every class is one forward pass:

1. Decode gray frames at a fixed rate, 48×27. Speech classes add a second pass that reads mono audio and never touches the picture.
2. Turn the samples into one score: luma change, center motion, border motion, the bottom strip, or loudness.
3. Open and close spans with hysteresis, or at local peaks, then bridge short gaps, drop flickers, and split anything longer than that class's cap at the quietest interior sample.
4. Pad the boundary by a fixed overlap so an action sitting on the cut is still inside a span.

Rates and caps are in `aintropy_chunker/taxonomy.py`. They were set before this run.

| Class | Used for | Boundary | Sample | Cap |
| --- | --- | --- | --- | --- |
| meeting | Meeting, no screen share | Speech versus silence | 1 fps + audio | 5–90 s |
| meeting_screen | Meeting with a shared screen | Silence, plus a luma jump for a slide | 2 fps + audio | 3–60 s |
| surveillance | Static cameras | Motion above the 90th percentile. The rest is `idle` | 2 fps | 0.5–30 s |
| sports | Field, court, track | Play versus break from motion | 4 fps | 2–45 s |
| gameplay | HUD-driven play | Center motion, plus a border change only while the center is quiet | 4 fps | 2–20 s |
| performance | Concert, stage, magic | Shot peaks and audio onsets | 2 fps + audio | 4–60 s |
| podcast | Lecture, interview | Same speech rule as a meeting | 1 fps + audio | 5–90 s |
| news | Broadcast news | Speech, plus a lower-third change that is also a shot change above the strip | 2 fps + audio | 4–90 s |
| narrative, lifestyle | Film, travel, fashion | Shot peaks | 2 fps | 2–45 s |
| wildlife | Slow observation | Only the strongest peaks, so a long take stays one span | 1 fps | 8–180 s |
| egocentric | Hands, craft, food | Motion, shorter cap than sports | 4 fps | 2–30 s |
| generic | Router abstained | Shot peaks, 30 s cap | 2 fps | 2–30 s |

`concert` is the performance cutter. A meeting without a screen is the speech cutter. A ticker that only moves the bottom strip does not open a news package; the picture above the strip has to change too.

## Cost and scale

Work per video is proportional to its duration. The sample rate does not grow with the file, and no video is compared with another. A corpus of any size is the sum of independent jobs.

On this sample, 25.9 hours, the decode is 1.72 seconds per minute of source. Short videos cost 1.44 s/min and long videos 1.77 s/min, so an hour does not get more expensive per minute than a minute does. Four workers finished the 90 files in about 12 minutes of wall clock, 45 core-minutes. At the same 4-vCPU rate used for the compression estimate, that is about $0.03.

The whole pass emits 14,707 spans and covers every video from start to end. A second upload of the same file can skip the decode; the span list is the cache key's payload. Nothing in the cutter has a term in (number of videos)² or (duration)².

## Score

Video-MME has no human chunk boundaries. The reference is computed from the same samples with a rule that is not the cutter: runs or peaks above the 80th percentile. Production hysteresis uses the 60th and 35th, surveillance uses the 90th, and shot peaks use the 90th. A reference event that no span contains whole is a split. A span that holds more events than the class allows is a merge. Regret is half of each. Lower is better.

Two baselines see the same samples. Uniform cuts the file into windows of that class's cap. Generic is shot peaks for every class, 2–30 s, no audio.

| System | Regret |
| --- | ---: |
| Uniform windows | 0.449 |
| Generic shot peaks | 0.304 |
| Class cutter | **0.225** |

81% of spans fall inside the class duration band, overlap included. Coverage is 1.

| Class | Videos | Cutter | Generic | Uniform | Mean span |
| --- | ---: | ---: | ---: | ---: | ---: |
| sports | 18 | **0.106** | 0.316 | 0.465 | 7.8 s |
| gameplay | 3 | **0.111** | 0.256 | 0.354 | 5.4 s |
| egocentric | 11 | **0.097** | 0.280 | 0.382 | 6.6 s |
| performance | 11 | **0.280** | 0.391 | 0.474 | 3.2 s |
| podcast | 18 | **0.182** | 0.199 | 0.429 | 11.9 s |
| narrative | 7 | 0.323 | 0.320 | 0.429 | 5.6 s |
| lifestyle | 11 | 0.332 | 0.331 | 0.486 | 5.5 s |
| news | 4 | 0.428 | 0.391 | 0.504 | 5.6 s |
| wildlife | 7 | 0.426 | 0.361 | 0.500 | 31.9 s |

Sports, gameplay, and egocentric are where a shot cutter is the wrong tool, and that is where the gap is largest. Narrative and lifestyle use shot peaks, so they tie the generic baseline and both beat uniform windows. Wildlife is cut sparsely on purpose; the reference counts ordinary peaks the policy refuses, and the generic cutter scores better on that definition. News still trails the generic cutter: the reference treats lower-third peaks as events, and the policy ignores a peak that is only the ticker.

Meetings, screen shares, and surveillance are implemented and covered by tests. This sample has no silver label for them, so they are not in the table.

## Deployment

The chunk router picks the class. This cutter does not. A worker handles one video: probe, decode at the class rate, write the span list, delete the samples. Workers do not talk. p95 time is a property of duration and the sample rate, not of how many other videos are in the corpus.

The indexer that consumes `results/chunks.jsonl` is a different job. It should skip `idle`, `break`, and `gap` when the question is about an event, and keep them when the question is about what happened in between.

## Limitations

The reference is a percentile of the same pixels, not a person marking rallies and slides. A class can lose that score by doing what it was built to do. Wildlife is the clear case.

Gray 48×27 cannot read a lower-third's words or a HUD's digits. It can see that the strip changed. Speech is loudness, not a speaker id, so two people talking over each other stay one span. A meeting that shares a screen for ten seconds inside an hour is still one class for the whole file; mixed videos want the chunker to be re-run on spans, which is another linear pass, not a different algorithm.

Per-video regrets and the span lists: `results/chunk_benchmark.json`, `results/chunks.jsonl`.

# Lossy conversion

A metadata gate in front of Qwen3-VL captioning. It does not re-encode the corpus. It decides which files should be replaced by a smaller proxy, and which proxy that is.

The benchmark is the [Video-MME 10% sample](https://huggingface.co/datasets/aintropy-ai/video-mme-sample10): 90 videos, 11.24 GB, 25.88 hours. Every file is already H.264, `yuv420p`, with AAC audio. Seventy-five are 1280×720, thirteen are 640×360, and two are a few rows short of 720. Video bitrate runs from 63 kb/s to 2211 kb/s, median 744 kb/s.

## Commands

```bash
python -m aintropy_compress benchmark
python -m aintropy_compress decide path/to/video.mp4
```

`make compress-benchmark` and `make compress-decide VIDEO=path/to/video.mp4` run the same steps.

`benchmark` probes each container with ffmpeg and writes `results/compress_benchmark.json`. It does not decode a frame. `decide` prints the same record for one file.

## What the gate decides

Qwen3-VL, through `qwen-vl-utils` with `image_patch_size=16`, samples at 2 fps, keeps at most 768 frames, and caps a frame at `768 × 32 × 32` pixels. A long video is squeezed further by the total-pixel budget `0.9 × 128000 × 32 × 32`, so a 54-minute file is 768 frames at 736×384. The model does not read the audio. Token count is that grid. A lower bitrate at the same grid does not change the token count. The only thing a smaller file saves is the bytes stored and the bytes pulled into the worker.

The proxy is that grid, written once:

- frame count and frame size from the rules above, never an upscale
- H.264, `yuv420p`, CRF 28, preset `veryfast`
- no audio

Files whose CRF 28 grid would be larger than the source are not re-encoded. Their audio is stripped with a stream copy when that remux has a positive net. Qwen3-VL never reads the AAC, and the subtitles already live in a separate file.

## Why this format

Four lossy recipes were timed on 20-second windows. Size and speed are taken from the worse window, so a recipe that still loses is not winning on an easy clip. The size base is H.264 CRF 23 at 1.15 bits per output pixel, which is above the worst CRF 23 window (1.08 bpp at 0.25 fps on the 2102 kb/s clip).

| Recipe | Size vs CRF 23 | Encode time vs CRF 23 | Corpus net | ROI |
| --- | ---: | ---: | ---: | ---: |
| H.264 CRF 23, `veryfast` | 1.00 | 1.0 | $1.01 | 18.4 |
| H.264 CRF 28, `veryfast` | 0.60 | 1.0 | **$1.09** | **19.3** |
| HEVC CRF 28, `veryfast` | 0.58 | 3.7 | $0.94 | 4.5 |
| AV1 CRF 32, SVT preset 8 | 0.34 | 3.7 | $1.00 | 4.8 |

CRF 28 is the same encode as CRF 23 and 40% fewer bytes, so its net is higher on every file. HEVC was within a few percent of H.264 CRF 28 on the fat window and 3 to 4 times slower (`x265` at 26× realtime, `x264` at 71× to 169×). AV1 is the smallest file. On a single fat video the extra bytes do not pay for the slower encode, and across the 90 the extra net does not either. A per-video mix (AV1 on 33, CRF 28 on 41, remux on 16) nets $1.10, a cent above one format. The fleet ships one encoder.

A full-frame-rate CRF re-encode is the wrong tool on this corpus. CRF 23 at the original frame rate grew a 647 kb/s video to 1437 kb/s. CRF 28 at the original frame rate grew a 130 kb/s video to 161 kb/s and only cut a 2211 kb/s video to 1483 kb/s. The bytes the model never samples are the whole saving.

## Prices

Fixed before the rollup. Storage and egress are the published S3 Standard and data-transfer-out rates. The CPU rate is one wall-clock hour of a 4-vCPU encoder, because `libx264` uses several cores. The GPU rate is one L4-class hour. The link is 100 MiB/s. The registered invoice is one read and one month of storage, and the proxy replaces the original.

| Rate | Value |
| --- | ---: |
| Storage | $0.023 per GB-month |
| Egress | $0.09 per GB |
| Encoder | $0.17 per wall-clock hour |
| GPU, blocked on the download | $0.80 per hour |
| Encode speed, 720p | 70× realtime |
| Encode speed, 360p | 250× realtime |
| Remux | 200 MB/s |

Encode seconds are `duration / realtime`. 720p H.264 CRF 23 at 2 fps measured 71× on the slowest window, so 70× bills a slightly longer encode. 360p decode measured about 400×, so 250× bills a longer one.

## Results

74 videos are re-encoded. 16 are remuxed. None are left untouched. Output is 1.28 GB. The encode is 19.9 minutes of wall clock and $0.056. Net on the registered invoice is $1.09. ROI, net divided by encode cost, is 19.3. A month of storage on the deleted bytes covers the encode by itself on the fat files: the median break-even read count on the 74 is 0.

| Bucket | Videos | Re-encode | Remux | Before | After |
| --- | ---: | ---: | ---: | ---: | ---: |
| short | 30 | 17 | 13 | 0.32 GB | 0.22 GB |
| medium | 30 | 27 | 3 | 1.77 GB | 0.52 GB |
| long | 30 | 30 | 0 | 9.15 GB | 0.55 GB |

The long bucket is the decision. `4qYqPmIO0v0` is 54.6 minutes and 914 MB. The proxy is 768 frames at 736×384, 19 MB, 47 seconds of encode, net $0.10.

The same actions under three invoices:

| Invoice | Net | ROI |
| --- | ---: | ---: |
| One read at $0.09/GB, keep the proxy a month | $1.09 | 19.3 |
| Same-region read (egress $0), keep the proxy a month | $0.19 | 3.4 |
| One free read, delete the file after the caption | −$0.035 | −0.63 |

Caption tokens are 7,768,321 either way. The forward pass does not get cheaper.

## When to convert

Convert when the proxy replaces a stored object that will be read again, or when the read is billed by the gigabyte. On this corpus that is the 74 files whose CRF 28 grid is smaller than the source. The other 16 only lose their audio.

Do not convert for a single caption on a free link if the file is deleted afterwards. The GPU waits about $0.02 less and the encode costs $0.056.

## Limitations

The byte model is one bits-per-pixel number from a 20-second window, not a content-adaptive encode. Sports will land above it and talking heads below it. The gate uses the high number, so a file that still clears it is not an artifact of a quiet clip. No VMAF and no caption A/B was run. CRF 28 is a second H.264 generation on top of a YouTube encode, and small on-screen text is where that shows up. AV1 CRF 32 is a different quality scale; it is rejected on encode cost, not on a tied picture.

Stripping audio is right for Qwen3-VL and wrong for a model that hears. The 78 subtitle files are untouched.

The realtime factors are from this machine's ffmpeg, derated, not a full 11 GB cloud encode. Prices are list rates. A corpus with ProRes or 4K mezzanine files would move the same gate much further toward "encode"; this one is already a distribution codec, and the saving is the frames and pixels the sampler drops.

Per-video scores: `results/compress_benchmark.json`.

# Query-intent router

A lightweight router for an incoming question. It chooses the index that should retrieve the evidence: a frame, a section, or the whole video.

The benchmark is the [Video-MME 10% sample](https://huggingface.co/datasets/aintropy-ai/video-mme-sample10) (90 videos, 270 questions). Scores below are out-of-fold on those questions. The upload-time chunk router is documented further down. One decides how a video is cut. This one decides which of those cuts a question reads. They do not call each other.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m aintropy_intent download
python -m unittest discover -s tests -v
python -m aintropy_intent benchmark
python -m aintropy_intent classify "How many bridges can be spotted in the video?"
```

`make setup`, `make test`, `make intent-benchmark`, and `make intent-classify QUERY="How many bridges can be spotted in the video?"` run the same steps.

`download` fetches the questions and the manifest. It does not fetch the videos. This router never opens one.

Benchmark output is `results/intent_benchmark.json`. The fitted router is `results/intent_router.joblib`.

## What the router decides

Every Video-MME task type in the sample maps onto one scope. The map is `SILVER_MAP` in `aintropy_intent/taxonomy.py`. It was fixed before the benchmark. Video-MME does not annotate retrieval scope, so the task type is a proxy, and the limitations section says where the proxy is noisy.

| Scope | Task types | Questions | Treatment |
| --- | --- | ---: | --- |
| frame | OCR, spatial perception, object recognition, attribute perception | 93 | Keyframe index and OCR posting list. Return frames. Do not expand the hit in time. |
| section | Action recognition, action reasoning, temporal perception, temporal reasoning, spatial reasoning, object reasoning | 121 | Clip embeddings and subtitle segments. Return the span plus one neighboring chunk on each side. |
| whole_video | Information synopsis, counting | 56 | One summary embedding per video and the full transcript as a document. Return the video. |

A frame question on a podcast still reads the sparse frames the chunk router stored for that video. The scope picks the index. The chunk class picks what is inside it.

Confidence 0.50 is fixed in `taxonomy.py` and was not tuned. Three-way chance is 1/3. Below 0.50 the router fans out to all three indexes and merges them. A fan-out costs 0.45, which is more than answering a section question from the whole-video index (0.40) and less than missing a section by reading only a frame (0.85).

## Feature engineering

The feature code sees the question string and nothing else. Options, the answer letter, `task_type`, domain, and duration are not features. Those would leak the silver label, and an open query has no options.

The shipped vector has 25 numbers, all counted from the string:

- **Length.** `log(1 + characters)`, `log(1 + tokens)`, token count, mean token length, clause marks (commas, semicolons, and the word "and").
- **Shape.** Share of letters that are uppercase, share of characters that are digits, and whether the question contains a quote.
- **Question word.** A one-hot of the first wh-word in the first eight tokens: what, why, how, when, where, which, who.
- **Scope cues.** Counts of fixed phrases and words. `cue_count` is "how many", "how often", "exact number". `cue_whole` is synopsis wording ("what is this video about", "primary focus", "main topic"). `cue_frame` is color, clothing, and on-screen layout ("what color", "wearing", "on the left", "on the screen"). `cue_order` is chronological order and sequence. `cue_section` is "how did", "what happened", "at the end", "just after". Single-word buckets cover temporal, spatial, attribute, on-screen text, and causal wording.

"in the video" is on almost every question here, so it is not a cue. "how much" and "number of" are shared with on-screen figures, so they are not count cues. The lists are in `aintropy_intent/features.py`.

A 128-bucket hash of content unigrams and bigrams was the other candidate. English stopwords are removed before the hash, so "how many" stays in `cue_count` instead of being thrown away as two stopwords. Collisions add or subtract at random (`alternate_sign`) so they do not systematically push one class. Each feature is z-scored inside the training fold. The classifier is L2 logistic regression, `C=1`, with balanced class weights. `C` was not grid-searched.

The hash does not ship. On the same folds it raised retrieval regret from 0.192 to 0.212 and dropped macro-F1 from 0.604 to 0.534. The content words are names from one video ("lava", "Polonius"), and the split keeps a video entirely on one side, so those n-grams do not transfer. The deploy rule was fixed first: ship the hand cues unless the hash beats them by more than 0.01 regret. It did not. The shipped model is 25 × 3 weights plus 3 intercepts: 78 parameters, and a model file of 3,037 bytes.

A depth-3 gradient boosting tree on the hashed vectors scored 0.597 macro-F1 and 0.198 regret. It did not beat the linear cues, and it was not eligible to ship. The linear model is the one on the query path.

Why this model and not a language model: a 7B model is accurate at reading a question and far too slow and large to run on every query. Routing needs the scope cues (a count, a color, an order), which these features count directly. The lexicon rule in the results is those same cues with no fitted weights, so the coefficients have to earn their keep.

## Deployment

On paper this is a stateless CPU function on the query path, in front of the indexes. The cost does not grow with the number of videos. The classifier only chooses an index. The index lookup is downstream and is not in the latency below.

1. A query arrives as a string. The worker lowercases it, collapses whitespace, and counts the 25 cues. No GPU, no video, no hash on this path.
2. The logistic regression returns a scope and a probability. At or above 0.50, the worker queries that index and follows the treatment in the table. Below 0.50, it queries all three and merges, keeping a frame hit that falls inside a returned span.
3. The route is cached on a hash of the normalized question. A repeated query does not recompute the vector.
4. Workers scale horizontally. One question does not talk to another. p95 latency is a property of counting phrases in a short string.
5. A daily audit samples routes for a human or a heavier model. Drift in the scope mix, in confidence, and in audit disagreement is the page to watch. The linear model can be refit from that audit set without changing the feature code.

The fitted file `results/intent_router.joblib` is the artifact a worker loads. It was fit on all 270 questions for deployment. The numbers in the benchmark are not from that fit. They are from stratified 5-fold predictions grouped by video, so each question is scored by a model that did not train on it or on the other questions from the same video. Five folds leave every scope in every training fold.

## Metrics

Standard scores:

- **Accuracy** and **balanced accuracy**. Balanced accuracy is the mean of per-scope recall, so whole-video (56 questions) counts as much as section (121).
- **Macro-F1** and **weighted-F1**. Macro-F1 is the headline classification score, because a router that always returns section does not use the other two indexes.
- **Cohen's kappa**. Agreement after correcting for a chance guess.

Task-specific scores:

- **Retrieval regret.** For a true scope `y` and a predicted scope `ŷ`:
  - `0` if they match
  - `0.15 + 0.70 * under + 0.25 * over` otherwise
  - `under` is how many ranks the prediction narrowed, `over` is how many it widened
  - Rank is 2 for frame, 1 for section, and 0 for whole_video
  - The reported regret is the mean of those costs divided by `1.55` (the cost of sending a whole-video question to the frame index). It lies in `[0, 1]`. Lower is better.
- **Under-retrieve rate.** The fraction of questions sent to a narrower index than they need. This is the failure that drops evidence.
- **Regret with fan-out.** If the top probability is below 0.50, the question pays the fan-out cost `0.45` instead of the predicted scope cost. The threshold was fixed before the run.

Uncertainty is a stratified bootstrap: questions are resampled with replacement inside each scope, 1000 times, and the 2.5 and 97.5 percentiles are the 95% interval.

Baselines on the same folds: majority scope, the untaught lexicon rule, logistic regression on the 25 cues plus the 128 hash buckets, and the depth-3 tree on those hashed vectors.

## Results

Out-of-fold on all 270 questions. Each score is from a model that did not train on that question or on its video. The 95% intervals are a stratified bootstrap with 1000 resamples.

| System | Macro-F1 | Balanced accuracy | Cohen's kappa | Retrieval regret | Under-retrieve rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Majority (always section) | 0.206 | 0.333 | 0.000 | 0.203 | 0.207 |
| Lexicon rule | 0.547 | 0.548 | 0.304 | **0.145** | **0.126** |
| Hash plus cues (153 features) | 0.534 | 0.544 | 0.266 | 0.212 | 0.230 |
| Depth-3 tree on the hash | 0.597 | 0.584 | 0.336 | 0.198 | 0.226 |
| Router (25 cues) | **0.604** | **0.615** | **0.379** | 0.192 | 0.207 |

Router macro-F1 95% interval: 0.544 to 0.661. Retrieval regret 95% interval: 0.159 to 0.222. Plain accuracy is 0.596 and weighted F1 is 0.598.

Sending low-confidence questions (top probability under 0.50) to all three indexes lowers regret from 0.192 to 0.183. That fires on 33% of questions. Many of those are "which of the following" with no scope cue, and a flat probability is the case fan-out is for.

| Scope | Precision | Recall | F1 | Questions |
| --- | ---: | ---: | ---: | ---: |
| frame | 0.50 | 0.56 | 0.53 | 93 |
| section | 0.68 | 0.57 | 0.62 | 121 |
| whole_video | 0.62 | 0.71 | 0.66 | 56 |

The largest weights match the treatments. Whole-video loads on `cue_count` (+1.24) and `cue_whole` (+0.88). Frame loads on `cue_frame` (+0.96) and against "why" and synopsis cues. Section loads against `cue_count` (−1.04) and on `q_how` (+0.59) and `cue_order` (+0.54).

| Task type | Scope | Accuracy | Questions |
| --- | --- | ---: | ---: |
| Counting Problem | whole_video | 0.950 | 20 |
| Temporal Reasoning | section | 0.882 | 17 |
| Attribute Perception | frame | 0.759 | 29 |
| Spatial Perception | frame | 0.750 | 4 |
| Action Reasoning | section | 0.708 | 24 |
| Information Synopsis | whole_video | 0.583 | 36 |
| Object Recognition | frame | 0.550 | 40 |
| Object Reasoning | section | 0.537 | 41 |
| Temporal Perception | section | 0.400 | 5 |
| Action Recognition | section | 0.385 | 26 |
| Spatial Reasoning | section | 0.375 | 8 |
| OCR Problems | frame | 0.250 | 20 |

Counting and temporal order are where the wording and the scope agree, and that is where the router is sharp. OCR is where they do not: "what is the driving range of Tesla Model X" is a frame in the crosswalk because the figure is on screen, and the sentence has no frame cue.

The lexicon rule has the lowest regret (0.145) and the worst frame recall (0.183, F1 0.286, against the router's frame F1 0.528). It sends almost everything that is not a count or a synopsis to the section index. A section lookup of a frame question costs only 0.40 in this metric, so refusing the frame index looks cheap. The router is the system that actually uses all three treatments. Its under-retrieve rate ties the majority (0.207): it recovers whole-video questions (recall 0.71) and pays that back with section questions sent to frames (40 of 121). Twelve whole-video questions are sent all the way to frames, which is the worst pair.

Latency is the phrase counts, not the dot product. Median 0.146 ms per question, 95th percentile 0.207 ms, measured on the shipped path with the hash turned off. The fitted file is 3,037 bytes.

Full confusion matrix, coefficients, and per-question predictions: `results/intent_benchmark.json`.

## Limitations

The silver labels are task types. A counting question about "the first few seconds" is still whole-video in the map, because dropping a span corrupts a count, even when the wording names a section. An attribute question about how lava changes color is a frame in the map and a change over time in the sentence. An OCR question often asks for a number or a name and never says that the answer is written down. Some errors are the crosswalk.

The cues are English. A question with none of them falls through to a flat probability and then to fan-out, which is the safe path. The router reads one question at a time. It does not resolve "the same man" back to an earlier query, and it does not open the video to check that the thing being asked about is visible.

The regret metric under-prices a correct frame route. Use macro-F1 when the question is whether all three indexes are actually selected. Use regret when the question is whether evidence was dropped.

# Chunking-route video classifier

A lightweight router for an incoming video. It does not describe the video. It chooses the chunker that should index it: gameplay, sports, egocentric footage, podcast, wildlife, performance, narrative, news, or lifestyle.

The benchmark is the [Video-MME 10% sample](https://huggingface.co/datasets/aintropy-ai/video-mme-sample10) (90 videos, 270 questions). Scores below are out-of-fold on that sample.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m aintropy_classifier download
python -m unittest discover -s tests -v
python -m aintropy_classifier benchmark
python -m aintropy_classifier classify path/to/video.mp4
```

`make setup`, `make download`, `make test`, `make benchmark`, and `make classify VIDEO=path/to/video.mp4` run the same steps.

`download` fetches the sample, including the 11 GB of video. Metadata only:

```bash
python -m aintropy_classifier download --metadata-only
```

Benchmark output is written to `results/benchmark.json`. The fitted router is `results/chunk_router.joblib`. Feature vectors are cached in `results/features.jsonl`, so a second benchmark run does not decode the videos again.

## What the router decides

Chunking here builds an index that can perceive what happened. A podcast and a football match need different boundaries, different frame rates, and different side signals (speech turns versus play/break, HUD versus scoreboard, head motion versus a locked-off shot).

| Class | When to use it | Chunker |
| --- | --- | --- |
| gameplay | Esports and other HUD-driven play | Action spikes and HUD-stable segments. Dense frames. Route for action-state and collision checks. |
| sports | Field, court, track, and exercise | Play/break splits from motion energy and scoreboard changes. One rally or down per chunk. |
| egocentric | Hands, craft, food, daily activity | Interaction windows and camera-motion pauses. Route for SLAM trajectory recovery. |
| podcast | Lecture, explainer, interview | Sparse frames plus speaker-turn and silence boundaries. No shot detection. |
| wildlife | Nature and observational footage | Slow pooling. A chunk opens when an animal, landscape, or behavior appears. |
| performance | Stage, magic, acrobatics, variety | Act or musical-phrase boundaries from audio onsets and cuts. |
| narrative | Film, animation, documentary | Shot boundaries, merged into scenes when the picture stays similar. |
| news | Broadcast news | Story packages: anchor versus b-roll, lower-thirds, speech pauses. |
| lifestyle | Fashion and travel | Splits on location, outfit, or activity change. |
| generic | Confidence below 0.40 | Shot boundaries at a low frame rate. The safe default. |

Confidence 0.40 is fixed in `aintropy_classifier/taxonomy.py` and was not tuned on the benchmark.

Video-MME does not annotate chunking type. The benchmark uses a fixed crosswalk from `sub_category` to the class above (`SILVER_MAP` in `taxonomy.py`). Geography stands in for wildlife, because the sample has no separate animal class and those videos are slow observational nature footage. Handicraft, food, and daily life stand in for egocentric, because they are activity footage whose chunker follows the hands rather than the shot. The crosswalk is a proxy. The limitations section says where it is noisy.

## Feature engineering

Decoding a full hour of video is the wrong cost for a routing decision. The extractor seeks to 12 timestamps spread from 8% to 92% of the duration, reads one 96×54 RGB frame at each seek, and reads three 4-second mono audio windows at 16 kHz. The seeks run in parallel. A one-hour file costs about the same as a one-minute file, because the work does not grow with duration. On this sample the median video, including a 54-minute one, finishes in 0.24 seconds.

No subtitle text, question text, domain, or category name is used as a feature. Those would leak the silver label.

The 69 features, all computed in NumPy from those frames and windows:

- **Time.** `log(1 + duration)` and whether an audio stream exists.
- **Picture.** Mean and spread of luma, how much luma changes across the 12 frames, saturation, and the share of green. Green separates grass pitches and foliage from a studio.
- **People.** Fraction of skin-colored pixels, its spread across frames, and the same fraction inside the center crop. A talking head is a stable skin mass in the center. A pitch is not.
- **Change.** Mean, spread, and max of frame-to-frame luma error, plus the fraction of steps that look like cuts.
- **Layout.** Edge density, and the ratio of edge energy on the border to edge energy in the center. A gameplay HUD lives on the border. A face lives in the center.
- **Where the motion is.** Frame-difference energy in the center versus the border. Sports motion is in the middle of the frame. A shaky first-person camera moves the border too.
- **Camera motion.** Phase correlation between consecutive frames gives a global shift, its spread, the correlation peak, and how consistent the shift direction is. A pan has one direction. A match has many.
- **Sound.** RMS level and its spread, zero-crossing rate, spectral centroid, spectral flatness, silence fraction, energy of the 3–6 Hz loudness envelope (speech rhythm), and frame-to-frame loudness change. Podcasts are speech-rhythmic. Sports are noisy. Wildlife is often sparse or narrated over quiet beds.
- **Layout.** Mean red, green, and blue on a 3×4 grid, averaged across the 12 frames (36 numbers). This is a thumbnail, not a detector. It separates a green pitch, a dark stage, a flat cartoon, and a face-sized block in the center without a second model.

Each feature is z-scored inside the training fold. The classifier is L2 logistic regression, `C=1`, with balanced class weights. That is 69 × 9 weights plus 9 intercepts: 630 parameters, and a model file of 9.6 KB. `C` was not grid-searched. A depth-3 gradient boosting tree on the same vectors did not beat this line out of fold, so the linear model is the one that ships.

Why this model and not a video-language model: a 7B model is accurate at describing a clip and far too slow and large to run on every upload. Routing only needs the structure of the video (motion, speech, HUD, cuts), which these features measure directly. The motion-only baseline in the results is the same classifier on a single feature, so the rest of the vector has to earn its keep.

## Deployment

On paper this is a stateless CPU worker in front of the index.

1. An upload lands in object storage. A queue message carries the URI and a content hash.
2. The worker probes duration with ffmpeg, seeks to the 12 frame times and 3 audio windows, and builds the 69-vector. There is no GPU and no full decode.
3. The logistic regression returns a class and a probability. At or above 0.40, the worker dispatches the chunker in the table. Below 0.40, it dispatches the generic shot-boundary chunker. A wrong specialized chunker on a sports video drops events. The generic chunker is coarser, but it does not drop them as badly, which is why abstention has its own cost in the metric below.
4. The vector and the route are cached on the content hash. A re-upload does not re-decode.
5. Workers scale horizontally. One video does not talk to another. p95 latency is a property of seek time, not of model size.
6. A daily audit samples a small slice of routes for a human or a heavier model. Drift in the class mix, in confidence, and in audit disagreement is the page to watch. The linear model can be refit from that audit set without changing the feature code.

The fitted file `results/chunk_router.joblib` is the artifact a worker loads. It was fit on all 90 sample videos for deployment. The numbers in the benchmark are not from that fit. They are from stratified 3-fold predictions, so each video is scored by a model that did not train on it. Three folds are the maximum that still leaves every class, including gameplay (3 videos), inside each training fold.

## Metrics

Standard scores:

- **Accuracy** and **balanced accuracy**. Balanced accuracy is the mean of per-class recall, so a class with 3 videos counts as much as a class with 18.
- **Macro-F1** and **weighted-F1**. Macro-F1 is the headline classification score.
- **Cohen's kappa**. Agreement after correcting for a chance guess. Useful on a skewed 9-way label set.
- **Family accuracy.** Gameplay and sports share a chunker family, and so do podcast and news, and narrative, performance, and lifestyle. Family accuracy is the fraction of videos whose predicted chunker family matches.

Task-specific scores:

- **Chunking regret.** For a true class `y` and a predicted class `ŷ`:
  - `0` if they match
  - `0.25` if they differ but share a family
  - `0.40 + 1.00 * under + 0.35 * over` otherwise, where `under` is how many event-density ranks the prediction dropped and `over` is how many it added
  - Event-density rank is 2 for gameplay, sports, and egocentric, 1 for wildlife, performance, narrative, and lifestyle, and 0 for podcast and news
  - The reported regret is the mean of those costs divided by `2.40` (the cost of sending sports or gameplay to a podcast chunker). It lies in `[0, 1]`. Lower is better.
- **Under-chunk rate.** The fraction of videos whose predicted rank is coarser than the true rank. This is the failure that loses events.
- **Regret with abstention.** If the top probability is below 0.40, the video pays the generic-chunker cost `0.35` instead of the predicted class cost. The threshold was fixed before the run.

Uncertainty is a stratified bootstrap: videos are resampled with replacement inside each class, 1000 times, and the 2.5 and 97.5 percentiles are the 95% interval. The intervals are wide because several classes have fewer than 10 videos. That is reported rather than hidden.

Baselines on the same folds: majority class, and logistic regression on `temporal_mae_mean` alone.

## Results

Out-of-fold on all 90 videos. Each score is from a model that did not train on that video. The 95% intervals are a stratified bootstrap with 1000 resamples.

| System | Macro-F1 | Balanced accuracy | Cohen's kappa | Family accuracy | Chunking regret | Under-chunk rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Majority class | 0.037 | 0.111 | 0.000 | 0.244 | 0.594 | 0.756 |
| Motion only (one feature) | 0.131 | 0.197 | 0.067 | 0.256 | 0.316 | 0.278 |
| Router (69 features) | **0.345** | **0.339** | **0.287** | **0.522** | **0.217** | **0.189** |

Router macro-F1 95% interval: 0.224 to 0.446. Chunking regret 95% interval: 0.171 to 0.266. Plain accuracy is 0.389 and weighted F1 is 0.383. Those two look kinder than macro-F1 because sports is a large class and the router is good at it.

Sending low-confidence videos (top probability under 0.40) to the generic chunker lowers regret from 0.217 to 0.196. That fires on 12% of videos.

| Class | Precision | Recall | F1 | Videos |
| --- | ---: | ---: | ---: | ---: |
| gameplay | 0.50 | 0.33 | 0.40 | 3 |
| sports | 0.68 | 0.72 | 0.70 | 18 |
| egocentric | 0.40 | 0.55 | 0.46 | 11 |
| podcast | 0.31 | 0.28 | 0.29 | 18 |
| wildlife | 0.50 | 0.29 | 0.36 | 7 |
| performance | 0.38 | 0.45 | 0.42 | 11 |
| narrative | 0.00 | 0.00 | 0.00 | 7 |
| news | 0.33 | 0.25 | 0.29 | 4 |
| lifestyle | 0.18 | 0.18 | 0.18 | 11 |

Sports is the class where a wrong chunker drops the most events, and it is the class the router gets right (F1 0.70). Narrative (film, animation, documentary) is not separated: those seven videos are spread across the other produced-video classes. Several of those mistakes stay inside the scene family, which is why family accuracy (0.52) and regret (0.22) are healthier than macro-F1.

Latency is the decode, not the dot product. Median 0.24 seconds per video, 95th percentile 0.33 seconds. Per minute of source video the median is 0.026 seconds, so an hour is still a fraction of a second of work. The fitted file is 9,590 bytes.

Full confusion matrix, coefficients, and per-video predictions: `results/benchmark.json`.

## Limitations

The silver labels are topic labels. A geography video can be a narrated studio piece rather than wildlife, a life-tip video can be a screen recording rather than a podcast, and a daily-life video is not always head-mounted. Some errors are the crosswalk, not the picture. Gameplay has three videos, so its recall will swing hard between runs of the same fold split. The seed is fixed at 42 so this run is repeatable.

The router does not look inside a video for a mix of types. A podcast that cuts to a sports clip for ten seconds is still one route. Mixed videos want a second pass that classifies chunks, which is the job of the chunker this router selects, not of the router itself.

## Dataset

[aintropy-ai/video-mme-sample10](https://huggingface.co/datasets/aintropy-ai/video-mme-sample10): 90 videos, stratified 30 short, 30 medium, 30 long, seed 42. This is a 10% sample prepared for evaluation, not the original Video-MME release. Cite the original benchmark if you report against it:

```bibtex
@inproceedings{fu2025video,
  title={Video-MME: The First-Ever Comprehensive Evaluation Benchmark of Multi-modal LLMs in Video Analysis},
  author={Fu, Chaoyou and Dai, Yuhan and Luo, Yongdong and Li, Lei and Ren, Shuhuai and Zhang, Renrui and Wang, Zihan and Zhou, Chenyu and Shen, Yunhang and Zhang, Mengdan and others},
  booktitle={CVPR},
  year={2025}
}
```

Videos are downloaded into `data/video-mme-sample10/videos/` and are not committed.

## AIntropy Grader Bot

Install the GitHub App on this private repository before submitting:

https://github.com/apps/aintropy-grader-bot/installations/new

Choose your account, choose "Only select repositories", and select this repo.
