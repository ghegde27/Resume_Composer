# Flask Resume Composer

From the repository root, install the Flask dependencies in a virtual environment and start the local app.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r flask_impl/requirements.txt
python -m flask --app flask_impl run
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Use **Create new resume** to choose a template and start the guided editor. Use **Save as draft** in the editor to keep your current section and settings for later. The directory lists these under **Drafts**, with **Continue editing** for each. In **Saved resumes**, use **Save resume for JD** to save a separate version with its JD or role label.

Use **Switch template** above the preview to apply another layout to the same resume. Saving a draft or resume version records the selected layout so it reopens with that template.

The Flask app uses the repository's `resumes.db` and resume templates. Set `RESUME_DATABASE` to a different SQLite path if needed. Drafts are stored in Flask's instance database and associated with the current browser session. Flask generates and stores a local session key on first run. Set `RESUME_FLASK_SECRET` to supply your own key. Install a Chromium-based browser supported by the existing PDF renderer to download PDFs.
