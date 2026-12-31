# How to Run Smart SamadhanSathi from This Submission Folder

Because HackFusion 4.0 splits `Frontend/` and `Backend/` into separate folders, merge them into one working folder to run Python imports cleanly:

```powershell
# PowerShell (Windows)
New-Item -ItemType Directory -Force -Path run_app | Out-Null
Copy-Item -Recurse -Force 01_Source_Code\Frontend\* run_app\
Copy-Item -Recurse -Force 01_Source_Code\Backend\* run_app\
Copy-Item -Recurse -Force 01_Source_Code\Database\sql run_app\sql
Copy-Item -Recurse -Force 04_Test_Cases\Sample_Test_Data\tests run_app\tests
Copy-Item -Recurse -Force 04_Test_Cases\Sample_Test_Data\sample_photos run_app\sample_photos
Copy-Item -Recurse -Force 04_Test_Cases\Sample_Test_Data\baseline_data run_app\data
Copy-Item -Recurse -Force 04_Test_Cases\Sample_Test_Data\moc_data run_app\moc_data
Copy-Item -Force 01_Source_Code\Other_Files\requirements.txt run_app\
New-Item -ItemType Directory -Force -Path run_app\.streamlit | Out-Null
Copy-Item -Force 01_Source_Code\Other_Files\.streamlit\secrets.toml.example run_app\.streamlit\secrets.toml
# Fill in your credentials in run_app\.streamlit\secrets.toml, then:
cd run_app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

The app runs locally at `http://localhost:8501`.
Extension runtime state (`data/policy_runtime.db`) is created automatically on first run with V1 baseline counts (`30` categories, `20` departments).
