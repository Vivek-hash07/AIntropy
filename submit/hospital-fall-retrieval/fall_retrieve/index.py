"""CLIP retrieval through Pixeltable's embedding index."""

from __future__ import annotations

import os

from fall_retrieve.labels import Frame
from fall_retrieve.media import DATA
from fall_retrieve.taxonomy import CLIP_MODEL


def clip_orders(frames: list[Frame], queries: list[str]) -> list[list[str]]:
    """One ranked frame list per query. The index is CLIP on the room-camera still."""
    os.environ.setdefault("PIXELTABLE_HOME", str(DATA / "pixeltable"))
    import pixeltable as pxt
    from pixeltable.functions.huggingface import clip

    pxt.drop_dir("falls", force=True)
    pxt.create_dir("falls")
    table = pxt.create_table(
        "falls.frames",
        {
            "frame_id": pxt.String,
            "image": pxt.Image,
            "sequence": pxt.String,
        },
    )
    table.insert(
        [
            {
                "frame_id": frame.frame_id,
                "image": str(frame.image),
                "sequence": frame.sequence,
            }
            for frame in frames
        ]
    )
    table.add_embedding_index("image", embedding=clip.using(model_id=CLIP_MODEL))

    orders: list[list[str]] = []
    for text in queries:
        similarity = table.image.similarity(string=text)
        rows = (
            table.order_by(similarity, asc=False)
            .limit(len(frames))
            .select(table.frame_id)
            .collect()
        )
        orders.append([str(row["frame_id"]) for row in rows])
    return orders
