import urllib.parse

import flask

from server.connection import check
from server.db import get_db as get_main_db
from server.models.schedule import Schedule
import server.worker as worker


def get_db():
  if not hasattr(flask.g, 'database'):
    setattr(flask.g, 'database', get_main_db())
  return getattr(flask.g, 'database')


def error(status, message):
  return flask.jsonify({'status': status, 'message': message}), status


def validate_schedule_post(data):
  message = None
  if not data:
    message = 'A JSON payload is required'
  elif 'email' not in data:
    message = 'The field `email` is required'
  elif 'url' not in data:
    message = 'The field `url` is required'
  elif urllib.parse.urlparse(str(data['url'])).scheme != 'gemini':
    message = 'The field `url` must be a gemini:// URL'
  elif 'every_secs' not in data:
    message = 'The field `every_secs` is required'
  else:
    every_secs_int = None
    try:
      every_secs_int = int(data['every_secs'])
    except (TypeError, ValueError):
      message = 'The field `every_secs` must be able to be converted to an integer'

    if every_secs_int is not None and (every_secs_int < 60 or
                                       every_secs_int > 3600):
      message = 'The field `every_secs` must be between 60 and 3600'

  if message is not None:
    return error(400, message)
  return None


def schedule_json(schedule):
  failing_since = schedule.first_failure_timestamp
  return flask.jsonify({
      'id': schedule.id_hex,
      'email': schedule.email,
      'url': schedule.url,
      'every_secs': schedule.every_secs,
      'running': schedule.is_running,
      'failing_since': failing_since.isoformat() + 'Z' if failing_since else None,
  })


def create_app():
  app = flask.Flask(__name__, static_folder='../frontend/dist')

  @app.teardown_appcontext
  def close_db(_exc):
    db = flask.g.pop('database', None)
    if db is not None:
      db.close()

  def load_schedule_or_404(id_hex):
    schedule = Schedule.from_hex(get_db(), id_hex)
    if schedule is None:
      flask.abort(flask.make_response(error(404, 'No schedule found with that id')))
    return schedule

  @app.route('/api/v1/check', methods=['POST'])
  def check_url():
    data = flask.request.get_json()
    if not data or not 'url' in data:
      return error(400, 'URL is required')

    result, message = check(data['url'])
    return flask.jsonify({'result': result, 'message': message})

  @app.route('/api/v1/schedule', methods=['POST'])
  def create_schedule():
    data = flask.request.get_json()
    resp = validate_schedule_post(data)
    if resp:
      return resp

    schedule = Schedule(get_db())
    schedule.insert(data['email'], data['url'], int(data['every_secs']))
    worker.send_id_email.delay(schedule.id_hex)

    return ('', 204)

  @app.route('/api/v1/schedule/<id_hex>', methods=['GET'])
  def get_schedule(id_hex):
    return schedule_json(load_schedule_or_404(id_hex))

  @app.route('/api/v1/schedule/<id_hex>/start', methods=['POST'])
  def start_schedule(id_hex):
    schedule = load_schedule_or_404(id_hex)
    schedule.start(worker.app)
    return schedule_json(schedule)

  @app.route('/api/v1/schedule/<id_hex>/stop', methods=['POST'])
  def stop_schedule(id_hex):
    schedule = load_schedule_or_404(id_hex)
    schedule.stop(worker.app)
    return schedule_json(schedule)

  @app.route('/api/v1/schedule/<id_hex>', methods=['DELETE'])
  def delete_schedule(id_hex):
    load_schedule_or_404(id_hex).delete(worker.app)
    return ('', 204)

  @app.route('/')
  def index():
    return app.send_static_file('index.html')

  @app.route('/<path:filename>')
  def send_static(filename):
    return app.send_static_file(filename)

  return app
