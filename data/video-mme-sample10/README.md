---
language:
- en
task_categories:
- video-text-to-text
- visual-question-answering
pretty_name: Video-MME 10% Sample
size_categories:
- n<1K
tags:
- video
- benchmark
- video-understanding
- multimodal
configs:
- config_name: default
  data_files:
  - split: test
    path: qa/test.jsonl
---

# Video-MME 10% Sample

A 10% random sample of the **Video-MME** benchmark: 90 of the 900 videos, with their 270 multiple-choice questions and 78 subtitle files. It was prepared by Aintropy for quick, low-cost evaluation runs and pipeline smoke tests.

**This is not the original dataset and not an official release.** The full benchmark, its paper and its leaderboard belong to the Video-MME authors:

- Original dataset on Hugging Face: https://huggingface.co/datasets/lmms-eval/Video-MME
- Paper: https://arxiv.org/abs/2405.21075

Please use the original repository for the full benchmark and for any reported results.

## Contents

| Path | Description |
|---|---|
| `videos/<youtube_id>.mp4` | 90 videos, 11.2 GB in total |
| `subtitles/<youtube_id>.srt` | 78 subtitle files (the other 12 videos have none in Video-MME) |
| `qa/test.jsonl` | 270 questions, 3 per video |
| `manifest.json` | Sampling parameters and the full list of video IDs |
| `sample_ids.txt` | The 90 YouTube IDs, one per line |
| `checksums.sha256` | SHA-256 of every file in this repository |

## How the sample was drawn

- The sampling unit is the video (identified by its YouTube ID), so all 3 questions for a video are always included together.
- The draw is stratified by duration: 30 short, 30 medium and 30 long videos, which is 10% of each 300-video bucket.
- Random seed 42, using Python's `random.Random(42)` over the sorted video IDs within each bucket.

## Question schema (`qa/test.jsonl`)

| Field | Meaning |
|---|---|
| `video_id` | YouTube ID. This matches the file names in `videos/` and `subtitles/`. |
| `question_id` | `<index>-<n>`, as in the original dataset. The numeric prefix is the original dataset's own video index. |
| `task_type` | One of the original Video-MME task types |
| `question`, `options`, `answer` | Question text, the four options (A to D) and the correct letter |
| `duration` | `short`, `medium` or `long` |
| `domain`, `sub_category` | Original Video-MME categories |

Note on IDs: in the original Hugging Face dataset, `video_id` is a numeric index (`001` to `900`) and `videoID` is the YouTube ID. Here, `video_id` holds the YouTube ID, and the numeric index is the prefix of `question_id`. The `url` column from the original is not included.

## Citation

If you use this data, please cite the original work:

```bibtex
@inproceedings{fu2025video,
  title={Video-mme: The first-ever comprehensive evaluation benchmark of multi-modal llms in video analysis},
  author={Fu, Chaoyou and Dai, Yuhan and Luo, Yongdong and Li, Lei and Ren, Shuhuai and Zhang, Renrui and Wang, Zihan and Zhou, Chenyu and Shen, Yunhang and Zhang, Mengdan and others},
  booktitle={CVPR},
  year={2025}
}
```
