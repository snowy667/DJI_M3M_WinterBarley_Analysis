"""Presentation-only sequential labels for existing source grid IDs."""

RGB_MASK_REVIEW_SOURCE_IDS = frozenset({171, 174, 176, 194, 195, 212, 241})
_PENDING_RGB_REVIEW_NOTES = frozenset({
    "未完成逐格RGB掩膜核查",
    "Grid-level RGB mask review has not been completed",
})


def review_note_for_display(note):
    """Hide the generic pending-review label without changing source data."""
    if note is None:
        return None
    try:
        if note != note:  # NaN
            return None
    except (TypeError, ValueError):
        pass
    text = str(note).strip()
    return None if not text or text in _PENDING_RGB_REVIEW_NOTES else text


def clear_pending_review_notes(frame):
    """Return a display copy with generic pending RGB notes left blank."""
    result = frame.copy()
    for column in ("review_note", "核查备注"):
        if column in result.columns:
            result[column] = result[column].map(
                lambda value: review_note_for_display(value) or ""
            )
    return result


def visual_grid_ids(grid):
    """Map source IDs to 1-based labels in stable source-ID order."""
    source_ids=sorted(int(value) for value in grid['region_id'].unique())
    return {source_id:index for index,source_id in enumerate(source_ids,start=1)}


def visual_grid_frame(frame,labels):
    """Return a display copy with sequential labels; never mutate source data."""
    result=frame.copy()
    for column in ('region_id','grid_id','Grid ID','编号','网格'):
        if column in result.columns:
            result[column]=result[column].map(lambda value:labels.get(int(value),value) if value==value else value)
    for column in ('source_neighbor_ids','插值源格','源格'):
        if column in result.columns:
            def map_sources(value):
                """把插值来源字符串中的原始网格编号映射为网页顺序编号，保留来源顺序和权重格式。"""
                if not isinstance(value,str) or not value.strip():return value
                return ';'.join(str(labels.get(int(source.strip()),source.strip())) for source in value.split(';'))
            result[column]=result[column].map(map_sources)
    return result


def grid_label_formatter(labels):
    """生成把原始网格编号转成网页连续显示编号的格式化函数。"""
    return lambda source_id:str(labels[int(source_id)])
