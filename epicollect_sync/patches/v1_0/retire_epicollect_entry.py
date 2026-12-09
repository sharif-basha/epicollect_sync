"""Give the form still synced into version 0.1's Epicollect Entry its own DocType, then delete Epicollect Entry
(or keep it as a site DocType if rows of no project are left in it)."""
from epicollect_sync import legacy


def execute():
	print(f"Epicollect Entry: {legacy.run()}")
