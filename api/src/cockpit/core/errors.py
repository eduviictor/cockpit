class CockpitError(Exception):
    code = "error"

    def body(self) -> dict[str, str]:
        return {"error": self.code}


class SessionNotFoundError(CockpitError):
    code = "session_not_found"


class InvalidFolderError(CockpitError):
    code = "invalid_folder"


class InvalidStateError(CockpitError):
    code = "invalid_state"


class StalePermissionError(CockpitError):
    code = "stale_permission"


class LiveInTerminalError(CockpitError):
    code = "live_in_terminal"


class DangerConfirmationRequiredError(CockpitError):
    code = "danger_confirmation_required"


class NotSupervisedError(CockpitError):
    code = "not_supervised"


class UnknownAccountError(CockpitError):
    code = "unknown_account"


class UpdateInProgressError(CockpitError):
    code = "update_in_progress"


class SettingUnavailableError(CockpitError):
    code = "setting_unavailable"


class NotARepoError(CockpitError):
    code = "not_a_repo"


class WorktreeUnavailableError(CockpitError):
    code = "worktree_unavailable"


class AttachmentsUnavailableError(CockpitError):
    code = "attachments_unavailable"


class ArtifactNotFoundError(CockpitError):
    code = "artifact_not_found"


class AgentNotFoundError(CockpitError):
    code = "agent_not_found"


class RulesTooLargeError(CockpitError):
    code = "rules_too_large"


class RulesNotSupportedError(CockpitError):
    code = "rules_not_supported"


class InvalidRulesError(CockpitError):
    code = "invalid_rules"


class SettingsNotSupportedError(CockpitError):
    code = "settings_not_supported"


class InvalidSettingsError(CockpitError):
    code = "invalid_settings"

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field

    def body(self) -> dict[str, str]:
        return {"error": self.code, "field": self.field}
