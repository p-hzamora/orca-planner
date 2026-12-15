"""Which reader reads a picture, from what the process can offer."""

from orca_planner.bounded_context.workflow.domain.value_objects.reader_kind import (
    ReaderKind,
    ReaderSetting,
)


class ReaderSelection:
    """Pure choice between the Orca worker, the API reader and no reader."""

    @staticmethod
    def choose(
        *, orca_available: bool, reader_setting: ReaderSetting | None, key_present: bool
    ) -> ReaderKind:
        """Pick a reader.

        Args:
            orca_available: Whether an Orca workspace can run a worker.
            reader_setting: The configured reader, or None when none was set.
            key_present: Whether an API key is available.

        Returns:
            The worker when Orca is available and the API was not asked for; the API only when
            configured and keyed (a key alone never selects it); otherwise none.
        """
        match reader_setting:
            case None | ReaderSetting.WORKER:
                return ReaderKind.WORKER if orca_available else ReaderKind.NONE
            case ReaderSetting.API:
                return ReaderKind.API if key_present else ReaderKind.NONE
