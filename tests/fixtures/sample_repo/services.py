"""Service layer for the sample fixture repository."""


def run(model):
    """Execute the model by calling its save method.

    Args:
        model: Any object with a ``save()`` method.

    Returns:
        The return value of ``model.save()``.
    """
    return model.save()
