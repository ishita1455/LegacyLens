"""Entry point for the sample repository fixture.

Used by integration tests to verify full indexing round-trips through
both the Qdrant embedding pipeline and the Neo4j graph builder.
"""

from tests.fixtures.sample_repo import utils
from tests.fixtures.sample_repo import services
from tests.fixtures.sample_repo.models import UserModel


def main():
    """Run the sample workflow: calculate a value, build a model, and execute a service."""
    result = utils.calculate(2, 3)
    formatted = utils.format_result(result)

    model = UserModel()
    services.run(model)

    return formatted


if __name__ == "__main__":
    main()
