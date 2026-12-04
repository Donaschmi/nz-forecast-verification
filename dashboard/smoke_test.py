"""Run the dashboard headless against the local warehouse: python dashboard/smoke_test.py"""

from streamlit.testing.v1 import AppTest

at = AppTest.from_file("app.py", default_timeout=60)
at.run()
assert not at.exception, at.exception
at.selectbox[0].set_value("wind_speed_kt").run()
assert not at.exception, at.exception
print("dashboard OK")
