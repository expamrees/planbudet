def review_is_current(review,now):
    """An explicit operator approval may last until revoked; robots stays live."""
    return review is not None and (review.expires_at is None or review.expires_at>now)
