from datetime import datetime
import json
from unittest.mock import patch
import uuid

import pytest

from server.app import create_app, get_db
from server.db import db_test_fixture
from server.models.schedule import Schedule


class AppTest:

  @pytest.fixture
  def app(self):
    app = create_app()
    app.config['TESTING'] = True
    return app

  @pytest.fixture
  def db_test(self):
    yield from db_test_fixture()

  @patch('server.app.check')
  def test_check_url(self, mock_check, app):
    mock_check.return_value = (True, None)
    with app.test_client() as client:
      rv = client.post('/api/v1/check',
                       json={'url': 'gemini://foo.server.fake'})
      assert '200 OK' == rv.status
      assert {'result': True, 'message': None} == rv.get_json()

  @patch('server.app.check')
  def test_check_url_sends_back_msg(self, mock_check, app):
    mock_check.return_value = (False,
                               'Some kind of wacky error occured (NET_WACKY)')
    with app.test_client() as client:
      rv = client.post('/api/v1/check',
                       json={'url': 'gemini://foo.server.fake'})
      assert '200 OK' == rv.status
      assert {
          'result': False,
          'message': 'Some kind of wacky error occured (NET_WACKY)'
      } == rv.get_json()

  @patch('server.app.check')
  def test_check_url_no_json(self, mock_check, app):
    mock_check.return_value = (True, None)
    with app.test_client() as client:
      rv = client.post('/api/v1/check')
      assert '415 UNSUPPORTED MEDIA TYPE' == rv.status

  @patch('server.app.check')
  def test_check_url_no_url(self, mock_check, app):
    mock_check.return_value = (True, None)
    with app.test_client() as client:
      rv = client.post('/api/v1/check', json={'foo': 'bar'})
      assert '400 BAD REQUEST' == rv.status

  @patch('server.app.get_db')
  @patch('server.worker.send_id_email')
  def test_create_schedule(self, mock_send_id_email, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'gemini://foo.server.fake',
                           'every_secs': 60
                       })
      assert '204 NO CONTENT' == rv.status

    with db_test.cursor() as cursor:
      cursor.execute('SELECT id, email, url, every_secs FROM schedules')
      rows = cursor.fetchall()
    assert 1 == len(rows)
    id_, email, url, every_secs = rows[0]
    assert ('foo@bar.fake', 'gemini://foo.server.fake', 60) == (email, url,
                                                                every_secs)
    mock_send_id_email.delay.assert_called_once_with(
        Schedule(db_test, id_=id_).id_hex)

  @patch('server.app.get_db')
  def test_create_schedule_non_gemini_url(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'https://foo.server.fake',
                           'every_secs': 60
                       })
      assert '400 BAD REQUEST' == rv.status
      assert 'The field `url` must be a gemini:// URL' == rv.get_json(
      )['message']

  @patch('server.app.get_db')
  def test_create_schedule_missing_email(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'url': 'gemini://foo.server.fake',
                           'every_secs': 60
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status': 400,
          'message': 'The field `email` is required'
      } == rv.get_json()

  @patch('server.app.get_db')
  def test_create_schedule_missing_url(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'every_secs': 60
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status': 400,
          'message': 'The field `url` is required'
      } == rv.get_json()

  @patch('server.app.get_db')
  def test_create_schedule_missing_every_secs(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'gemini://foo.server.fake',
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status': 400,
          'message': 'The field `every_secs` is required'
      } == rv.get_json()

  @patch('server.app.get_db')
  def test_create_schedule_every_secs_not_int(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'gemini://foo.server.fake',
                           'every_secs': 'abc',
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status':
              400,
          'message':
              'The field `every_secs` must be able to be converted to an integer',
      } == rv.get_json()

  @patch('server.app.get_db')
  def test_create_schedule_every_secs_too_small(self, mock_get_db, app,
                                                db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'gemini://foo.server.fake',
                           'every_secs': '-100',
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status': 400,
          'message': 'The field `every_secs` must be between 60 and 3600',
      } == rv.get_json()

  @patch('server.app.get_db')
  def test_create_schedule_every_secs_too_big(self, mock_get_db, app, db_test):
    mock_get_db.return_value = db_test

    with app.test_client() as client:
      rv = client.post('/api/v1/schedule',
                       json={
                           'email': 'foo@bar.fake',
                           'url': 'gemini://foo.server.fake',
                           'every_secs': '5000',
                       })
      assert '400 BAD REQUEST' == rv.status
      assert {
          'status': 400,
          'message': 'The field `every_secs` must be between 60 and 3600',
      } == rv.get_json()

  @pytest.fixture
  def schedule(self, db_test):
    s = Schedule(db_test)
    s.insert('foo@bar.fake', 'gemini://foo.server.fake', 60)
    return s

  @pytest.fixture
  def client(self, app, db_test):
    with patch('server.app.get_db', return_value=db_test), \
        patch('server.models.schedule.RedBeatSchedulerEntry') as entry_cls:
      entry_cls.return_value.key = 'redbeat:run-check-x'
      with app.test_client() as client:
        yield client

  def test_get_schedule(self, client, schedule):
    rv = client.get(f'/api/v1/schedule/{schedule.id_hex}')
    assert '200 OK' == rv.status
    assert {
        'id': schedule.id_hex,
        'email': 'foo@bar.fake',
        'url': 'gemini://foo.server.fake',
        'every_secs': 60,
        'running': False,
        'failing_since': None,
    } == rv.get_json()

  def test_get_schedule_failing_since(self, client, schedule):
    schedule.set_first_failure_timestamp(datetime(2023, 1, 1, 12, 30))
    rv = client.get(f'/api/v1/schedule/{schedule.id_hex}')
    assert '2023-01-01T12:30:00Z' == rv.get_json()['failing_since']

  @pytest.mark.parametrize('method,path', [
      ('get', ''),
      ('post', '/start'),
      ('post', '/stop'),
      ('delete', ''),
  ])
  @pytest.mark.parametrize('id_hex', ['nope', uuid.uuid4().hex])
  def test_schedule_not_found(self, client, schedule, method, path, id_hex):
    rv = getattr(client, method)(f'/api/v1/schedule/{id_hex}{path}')
    assert '404 NOT FOUND' == rv.status
    assert 'No schedule found with that id' == rv.get_json()['message']

  def test_start_and_stop_schedule(self, client, schedule):
    rv = client.post(f'/api/v1/schedule/{schedule.id_hex}/start')
    assert '200 OK' == rv.status
    assert rv.get_json()['running']

    rv = client.post(f'/api/v1/schedule/{schedule.id_hex}/stop')
    assert '200 OK' == rv.status
    assert not rv.get_json()['running']

  def test_delete_schedule(self, client, schedule, db_test):
    client.post(f'/api/v1/schedule/{schedule.id_hex}/start')

    rv = client.delete(f'/api/v1/schedule/{schedule.id_hex}')

    assert '204 NO CONTENT' == rv.status
    assert Schedule.from_hex(db_test, schedule.id_hex) is None

  @patch('server.app.get_main_db')
  @patch('server.app.flask')
  def test_get_db(self, mock_flask, mock_get_main_db):
    db = get_db()
    assert db is not None
    assert hasattr(mock_flask.g, 'database')

    db_again = get_db()
    assert db_again == db
