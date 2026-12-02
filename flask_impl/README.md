# Flask Resume Composer

From the repository root, install the Flask dependencies in a virtual environment and start the local app.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r flask_impl/requirements.txt
python -m flask --app flask_impl run
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Use **Create new resume** to choose a template and start the guided editor. Use **Save as draft** in the editor to keep your current section and settings for later. The directory lists these under **Drafts**, with **Continue editing** for each. In **Saved resumes**, use **Save resume for JD** to save a separate version with its JD or role label.

On macOS, AirPlay Receiver can respond with **403 Forbidden** at `localhost:5000`. Open the IPv4 address `http://127.0.0.1:5000` shown above. If Flask reports that port 5000 is already in use, add `--port 5001` to the Flask command and open `http://127.0.0.1:5001`.

Use **Switch template** above the preview to apply another layout to the same resume. Saving a draft or resume version records the selected layout so it reopens with that template.

Under **Template & sections**, use **Formatting and colors** to choose a font family, body font size, employment bullet style, and bold or regular headings. Select **Apply changes** to refresh the preview. The same formatting is used for PDF downloads and stored with drafts and saved resume versions.

To reuse formatting, enter a name under **Formatting templates** and select **Save formatting**. This saves the current font, size, line spacing, heading weight, bullet style, and all three colors. Choose a saved template and select **Load formatting** to apply those styles to the active resume. Formatting templates are stored in the Flask instance database for the current browser session.

Open **AI settings** and choose a provider tab. Enter its model ID (for example, `qwen/qwen3.8-27b` on Groq) and API key, then select **Save and use** to make that provider active. Each provider keeps its own model and key, so you can switch back without re-entering credentials. Settings are stored per browser in the Flask instance database. Keys are masked in the form and encrypted using the Flask secret. If that secret changes, enter the keys again.

In **Contact & profile** or **Employment history**, enter text and select **AI Suggestions**. Your active provider receives only the text for that summary or achievement field. Edit the suggestion before selecting **Accept**, or choose **Reject** to keep your original. Use **Apply changes** or **Save as draft** to persist accepted text.

The Flask app uses the repository's `resumes.db` and resume templates. Set `RESUME_DATABASE` to a different SQLite path if needed. Drafts are stored in Flask's instance database and associated with the current browser session. Flask generates and stores a local session key on first run. Set `RESUME_FLASK_SECRET` to supply your own key. Install a Chromium-based browser supported by the existing PDF renderer to download PDFs.
