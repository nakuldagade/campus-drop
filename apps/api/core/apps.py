from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self) -> None:
        from .logging import configure_logging

        configure_logging()
        from django.contrib.auth.signals import user_logged_in

        from .services.account import track_session

        user_logged_in.connect(track_session, dispatch_uid="core-track-session")
