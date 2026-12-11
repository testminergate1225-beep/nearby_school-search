import json
import os
import subprocess
import sys

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder=None)


def last_json_line(text):
    """Return the last line of text that parses as a JSON object, or None."""
    for line in reversed((text or "").strip().splitlines()):
        try:
            value = json.loads(line)
            if isinstance(value, dict):
                return value
        except ValueError:
            continue
    return None


@app.route('/run-search')
def run_search():
    address = request.args.get('address', '').strip()
    radius = request.args.get('radius', '').strip()
    if not address or not radius:
        return jsonify({'status': 'error', 'output': 'Missing address or radius'}), 400

    try:
        result = subprocess.run(
            [sys.executable, 'search.py', address, radius],
            capture_output=True, text=True, timeout=120, cwd=BASE_DIR,
        )
    except subprocess.TimeoutExpired:
        return jsonify({'status': 'error', 'output': 'The search took too long. Try a smaller radius.'}), 504
    except Exception as e:
        return jsonify({'status': 'error', 'output': str(e)}), 500

    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        err = last_json_line(result.stderr)
        message = err.get('error') if err else 'Search failed.'
        return jsonify({'status': 'error', 'output': message}), 500

    summary = last_json_line(result.stdout) or {}
    return jsonify({'status': 'success', 'count': summary.get('count')})


# Serve the static pages and the result files
@app.route('/')
def root():
    return send_from_directory(BASE_DIR, 'index.html')


PUBLIC_EXTENSIONS = ('.html', '.json', '.css', '.js', '.png', '.svg', '.ico')


@app.route('/<path:filename>')
def static_files(filename):
    # Only serve front-end files, never the Python sources or the virtualenv
    if not filename.endswith(PUBLIC_EXTENSIONS) or filename.startswith('.'):
        return jsonify({'error': 'Not found'}), 404
    response = send_from_directory(BASE_DIR, filename)
    if filename.endswith('.json'):
        response.headers['Cache-Control'] = 'no-store'
    return response


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
