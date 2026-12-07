from epicollect_sync.targets import ensure_role


def before_install():
	ensure_role()


def after_migrate():
	ensure_role()
	# Migrate may re-import the workspace from the app's file; put the per-site form shortcuts back.
	from epicollect_sync.dashboards import ensure_workspace

	ensure_workspace()
