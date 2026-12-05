I'm building a life sciences workflow platform as a portfolio project, and the first slice now works: intake for sample manifests at an illustrative sequencing service.

You upload a CSV with a few details about the project. The service checks it against a versioned rule set, records the file's hash and every issue in PostgreSQL, and gives you a validation report as CSV or HTML. It is built with Python, FastAPI, SQLAlchemy and Streamlit, with CI on GitHub Actions.

One measured result: in a synthetic 12-row test file with 13 deliberate problems (12 errors, 1 warning), all 13 come back with the expected code and location after going from upload through the database to the report.

That shows the rules behave as written. It does not show how many mistakes they would catch in real submissions. I haven't measured that yet.

What it doesn't do yet matters too. There is no authentication, large files and concurrent uploads are untested, and a semicolon-separated export is rejected without saying that the separator is the problem. I wrote these down next to the results.

Next: reading scientific papers into structured fields, with a page reference for each.

#bioinformatics #python
