# Publish the lossy Python client

The **lossy** platform stays on your own server. PyPI distributes the small Python client and its README. Anyone can download a public PyPI release. The wheel and source archive contain no dashboard, database, server credentials or model files.

| Item | Name |
| --- | --- |
| Platform | `lossy` |
| Distribution on PyPI | `lossy-tracker` |
| Install after publishing | `python -m pip install lossy-tracker` |
| Import | `import lossy_tracker as lossy` |
| Version | `1.0.0` |

[The name lossy on PyPI](https://pypi.org/project/lossy/) already belongs to a different training logger. The distribution and import names used here avoid overwriting that project’s Python files. The candidate name `lossy-tracker` had no public listing when checked. Only an accepted first upload confirms availability and creates the project under your account.

## Publish the included release

1. Create an account on [PyPI](https://pypi.org/account/register/), verify your email and enable [two-factor authentication](https://docs.pypi.org/your-account/two-factor-authentication/). Save the recovery codes.
2. Review `client/README.md` and the two Python files in `client/lossy_tracker/`. If you change them, rebuild before uploading. The package does not declare a licence or ownership metadata on your behalf.
3. From [PyPI account settings](https://pypi.org/manage/account/#api-tokens), create a temporary API token for the first upload. Select **Entire account** because a new project has no project-specific token yet. Keep this token private. It is separate from your lossy dashboard key.
4. On macOS or Linux, open a terminal in the extracted `lossy` directory containing `dist/`. The release files have already been built. These commands create an isolated environment and validate both files.

```sh
python3 -m venv .publish-venv
source .publish-venv/bin/activate
python -m pip install --upgrade twine
python -m twine check --strict dist/*.whl dist/*.tar.gz
```

For Windows PowerShell, create the environment with `py -m venv .publish-venv` and activate it with `.\.publish-venv\Scripts\Activate.ps1`. The subsequent Python commands are the same.

5. Run the following command when you want the client to become public. At Twine's hidden prompt paste the **complete** PyPI token, including `pypi-`. Avoid including secrets in shell commands, project files or chat.

```sh
python -m twine upload dist/lossy_tracker-1.0.0-py3-none-any.whl dist/lossy_tracker-1.0.0.tar.gz
```

6. Confirm [the project listing](https://pypi.org/project/lossy-tracker/) is yours and shows both files. Revoke the temporary account-wide token. For future releases use a token scoped to the project or configure [Trusted Publishing](https://docs.pypi.org/trusted-publishers/).
7. On a training machine, install the published client into the Python environment used by your script.

```sh
python -m pip install lossy-tracker==1.0.0
python -c "import lossy_tracker as lossy; print(lossy.__version__)"
```

Until publication you can install the local release directly with `python -m pip install ./dist/lossy_tracker-1.0.0-py3-none-any.whl`.

## Connect to your own server

Set `LOSSY_URL` to your HTTPS origin and `LOSSY_API_KEY` to the key generated in **API keys** on the lossy dashboard. Your PyPI token must never be used by training scripts.

```python
import lossy_tracker as lossy

with lossy.init(project="First experiment", name="baseline") as run:
    run.log({"loss": 0.41}, step=0)
    run.test({"accuracy": 0.89}, step=0)
```

## Optional rehearsal on TestPyPI

TestPyPI has separate accounts and tokens. To rehearse, create an account and token on [TestPyPI](https://test.pypi.org/) and run `python -m twine upload --repository testpypi dist/*.whl dist/*.tar.gz`. This also makes the client publicly downloadable on that index. It does not reserve the production name.

## Future versions

Edit `client/lossy_tracker/__init__.py` and set `__version__` to a fresh version, for example `1.0.1`. Setuptools reads this value when building. Use a new output directory to avoid uploading old files. From the project root with the publishing environment active, run the following.

```sh
python -m pip install --upgrade build twine
python -m build ./client --outdir ./release-1.0.1
python -m twine check --strict release-1.0.1/*.whl release-1.0.1/*.tar.gz
```

Inspect the files and test a clean install before running `python -m twine upload release-1.0.1/*.whl release-1.0.1/*.tar.gz`. Published files cannot be replaced under the same filename. If one file of a release succeeded and the second failed, inspect the project page and retry just the missing file.

If PyPI rejects a new distribution name, choose a unique `[project].name` in `client/pyproject.toml` and update the install instructions before rebuilding. The existing Python import can stay `lossy_tracker`.

See the [official Python packaging tutorial](https://packaging.python.org/en/latest/tutorials/packaging-projects/) and [Twine reference](https://twine.readthedocs.io/en/stable/).
