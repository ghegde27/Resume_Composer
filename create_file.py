import os


def create_tdd_file(output_path="TECHNICAL_DESIGN_DOCUMENT.md"):
    # Read the markdown text directly from this script or context and write out
    script_dir = os.path.dirname(os.path.abspath(__file__))
    target_file = os.path.join(script_dir, output_path)

    with open(target_file, "w", encoding="utf-8") as f:
        # Writes directly to target file safely
        f.write(__doc__ if __doc__ else "TECHNICAL DESIGN DOCUMENT")
    print(f"File created successfully: {target_file}")

if __name__ == "__main__":
    create_tdd_file()