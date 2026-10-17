# Falls desk

A reviewer for a hospital-at-home service has a side-view room camera and a wearable. Someone reports that a person went down. The job is the timestamp. A person lying down on purpose is not the event.

The corpus is the [University of Rzeszow fall set](https://fenix.ur.edu.pl/~mkepski/ds/uf.html), camera 0 only: `fall-01` through `fall-10` and `adl-01` through `adl-10`. Depth features and the wearable trace come with the videos. This pass does not train a detector.

## Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m unittest discover -s tests -v
python -m fall_retrieve benchmark
python -m fall_retrieve query "a person lying on the floor after a fall"
```

`make setup`, `make test`, `make benchmark`, and `make query QUERY="a person lying on the floor after a fall"` run the same steps.

`benchmark` downloads the twenty RGB archives and the traces, samples every sixth PNG, and writes `results/fall_benchmark.json`. The first run also downloads CLIP.

## What a frame is

The PNG name is the frame number. The Kinect side view is treated as 30 fps, which is the rate that lines the wearable timestamps up with the clip. Every sixth frame is kept, so the sample is 5 per second. A frame the depth file does not list is dropped.

538 frames. 236 are from fall clips and 302 from activities of daily living. The posture label is the one in the depth file: `-1` not lying, `0` the transition, `1` lying. 391, 50, and 92 frames carry those labels. Of the 92 lying frames, 76 are in fall clips and 16 are in daily-living clips.

Three families, three paraphrases each. The paraphrase list was fixed before the run. A frame is relevant when:

| Family | Relevant frame | Base rate |
| --- | --- | ---: |
| fall_motion | Fall clip, label 0 | 0.093 |
| fall_floor | Fall clip, label 1 | 0.141 |
| upright | Label -1 | 0.727 |

Daily-living label 0 and daily-living label 1 are in the pool and are not relevant for the fall families. That is the hard negative: bending, sitting, lying down on purpose.

## How Pixeltable is used

The stills are rows in `falls.frames`. The image column carries a CLIP index:

```python
table.add_embedding_index(
    "image",
    embedding=clip.using(model_id="openai/clip-vit-base-patch32"),
)
similarity = table.image.similarity(string=query)
table.order_by(similarity, asc=False).limit(k).select(table.frame_id).collect()
```

`clip` is `pixeltable.functions.huggingface.clip`. The same UDF embeds the picture and the sentence, which is what makes a text query legal. Inserting the PNG, rather than a `frame_iterator` over an mp4, is so the row keeps the frame number the depth file uses.

The wearable is not inside the CLIP index. Peak acceleration in the two seconds ending at the frame is a column on the side. The gate keeps a frame at or above 2 g for a fall query and below 2 g for an upright query. Two g is above gravity. It was not chosen from the precision table. One calibration trace (`fall-01`) peaks at 6.8 g, so the cut sits inside the sensor.

Body height is column H from the depth file, in millimetres. The height list sorts low to high for a fall query and high to low for an upright query. It does not read the sentence. It reads which family the reviewer opened.

The blend is reciprocal rank fusion of the CLIP list and the height list, k = 60.

## Score

Precision@5 is the headline. Upright is 73% of the frames, so a hit rate would be saturated and MRR on that family is not a retrieval result. The macro is the unweighted mean of the three families, so upright does not cast three votes. The ship rule was fixed first: highest macro precision@5, and a gap under 0.01 is broken by macro MRR.

| System | Macro P@5 | Macro MRR | Transition P@5 | On the floor P@5 | Upright P@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Random | 0.333 | 0.724 | 0.067 | 0.267 | 0.667 |
| CLIP | 0.644 | 0.722 | **0.333** | 0.733 | 0.867 |
| CLIP, wearable gate | 0.622 | **0.849** | 0.133 | 0.867 | 0.867 |
| Height | 0.667 | 0.672 | 0.000 | **1.000** | **1.000** |
| CLIP fused with height | **0.733** | 0.812 | 0.200 | **1.000** | **1.000** |

The fused list ships. Macro precision 0.733 against 0.667 is outside the 0.01 tie band.

The macro is the wrong summary of the transition, and the table is there so that is visible. Height's precision on the transition is 0. The person is still off the floor, so the shortest silhouette is the wrong sort. CLIP is the only list that beats chance there (0.333 against a random 0.067 and a base rate of 0.093). Fusion pulls that 0.333 down to 0.200, and in exchange it keeps height's perfect score on the floor and on upright. One index that has to answer whichever sentence arrives is the fused list. A reviewer who already knows the report is "they are going down" should read the CLIP row and not the fused one.

The wearable gate does the same split. On the floor it moves precision from 0.733 to 0.867 and MRR from 0.778 to 1. On the transition it cuts precision from 0.333 to 0.133, while MRR rises from 0.556 to 0.714. The labeled transition is often still under 2 g. `fall-01` frame 109 is label 0 at 1.59 g, so the gate drops it. `fall-04` frame 43 is label 0 at 2.18 g, so the gate keeps it. The spike and the posture label are not the same instant.

"A person lying on the floor after a fall" returns `fall-03` at 6.4 s, 6.6 s, and 7.0 s, all label 1, all at 3.4 g. "A body tipping toward the ground" returns two upright daily-living frames first. The paraphrase is not free.

None of the top-5 lists, including the random one, contained one of the 16 daily-living lying frames. This sample does not show the couch-versus-floor error in the top 5. Height's perfect floor score means the shortest silhouettes in these twenty clips are falls. It does not mean a couch has been rejected.

## Limitations

The falls are acted in a lab, by a few people, in front of a Kinect. A night-time room with a blanket and a bed rail is a different picture. CLIP was not trained here.

Nine queries, three of them paraphrases of the same family. A family precision is an average of three. The random floor MRR of 0.778 is that sample size, not a property of chance: the base rate is 0.141.

The ceiling camera is not indexed. The depth file is the label and also the height feature, so the height list is scored against a label that was drawn from the same sensor. CLIP does not see that file. Comparing them is fair as a retrieval horse-race and unfair as a claim that height was an independent annotation.

Per-query tops and the family table: `results/fall_benchmark.json`.
