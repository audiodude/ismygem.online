from datetime import datetime, timezone
from unittest.mock import patch, MagicMock
import uuid

import pytest

from server.db import db_test_fixture
from server.models.schedule import Schedule
from server.worker import check_async, send_id_email, send_check_failed_email


@pytest.mark.usefixtures('db_test', autouse=True)
class WorkerTest:

  @pytest.fixture(autouse=True)
  def db_test(self):
    yield from db_test_fixture()

  @pytest.fixture
  def worker_db(self, db_test):
    # Tasks open and close their own connection; hand them the test db and
    # keep it open for the fixture's cleanup.
    with patch('server.worker.get_db', return_value=db_test), \
        patch.object(db_test, 'close'):
      yield db_test

  @pytest.fixture
  def schedule(self, db_test):
    s = Schedule(db_test)
    s.insert('bar@email.fake', 'gemini://foo.server.fake', 60)
    return s

  def reload(self, db, schedule):
    return Schedule.from_hex(db, schedule.id_hex)

  @patch('server.worker.check', return_value=(True, None))
  @patch('server.worker.send_check_failed_email')
  def test_check_async(self, mock_send_email, mock_check, worker_db, schedule):
    assert check_async(schedule.id_hex)
    mock_check.assert_called_once_with('gemini://foo.server.fake')
    mock_send_email.delay.assert_not_called()

  @patch('server.worker.check', return_value=(False, 'Some message'))
  @patch('server.worker.send_check_failed_email')
  def test_check_async_first_failure(self, mock_send_email, mock_check,
                                     worker_db, schedule):
    assert not check_async(schedule.id_hex)

    failed_at = self.reload(worker_db, schedule).first_failure_timestamp
    assert failed_at is not None
    args, _ = mock_send_email.delay.call_args
    assert int(args[3]) == int(
        failed_at.replace(tzinfo=timezone.utc).timestamp())
    assert ('gemini://foo.server.fake', 'bar@email.fake',
            'Some message') == args[:3]

  @patch('server.worker.check', return_value=(False, 'Some message'))
  @patch('server.worker.send_check_failed_email')
  def test_check_async_repeat_failure_no_email(self, mock_send_email,
                                               mock_check, worker_db,
                                               schedule):
    schedule.set_first_failure_timestamp(datetime(2023, 1, 1))

    assert not check_async(schedule.id_hex)

    mock_send_email.delay.assert_not_called()
    assert datetime(2023, 1, 1) == self.reload(
        worker_db, schedule).first_failure_timestamp

  @patch('server.worker.check', return_value=(True, None))
  @patch('server.worker.send_check_failed_email')
  def test_check_async_recovery_clears_failure(self, mock_send_email,
                                               mock_check, worker_db,
                                               schedule):
    schedule.set_first_failure_timestamp(datetime(2023, 1, 1))

    assert check_async(schedule.id_hex)

    assert self.reload(worker_db, schedule).first_failure_timestamp is None

  @patch('server.worker.check')
  def test_check_async_deleted_schedule(self, mock_check, worker_db):
    assert check_async(uuid.uuid4().hex) is None
    mock_check.assert_not_called()

  @patch('server.worker.requests.post')
  def test_send_id_email(self, mock_requests, worker_db, schedule):
    response = MagicMock()
    response.ok = True
    mock_requests.return_value = response

    send_id_email(schedule.id_hex)

    args, kwargs = mock_requests.call_args
    assert 1 == len(args)
    assert 'https://api.mailgun.net/v3/ismygem.online/messages' == args[0]

    assert kwargs.get('auth') is not None
    data = kwargs.get('data')
    assert data is not None
    assert 'bar@email.fake' == data['to']
    assert data['from']
    assert data['subject']
    assert schedule.url in data['subject']
    assert data['text']
    assert schedule.url in data['text']
    assert schedule.id_hex in data['text']

  @patch('server.worker.requests.post')
  def test_send_check_failed_email(self, mock_requests):
    response = MagicMock()
    response.ok = True
    mock_requests.return_value = response
    send_check_failed_email('gemini://foo.fake', 'bar@email.fake',
                            'Some message', 474487200)

    args, kwargs = mock_requests.call_args
    assert 1 == len(args)
    assert 'https://api.mailgun.net/v3/ismygem.online/messages' == args[0]

    assert kwargs.get('auth') is not None
    data = kwargs.get('data')
    assert data is not None
    assert 'bar@email.fake' == data['to']
    assert data['from']
    assert data['subject']
    assert data['text']
    assert 'Sun, Jan 13 1985' in data['text']
    assert '1985-01-13' in data['text']
    assert '18:00:00' in data['text']
