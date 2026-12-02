from datetime import datetime
from unittest.mock import MagicMock, patch
import uuid

import pytest

from server.db import db_test_fixture
from server.models.schedule import Schedule


@pytest.mark.usefixtures('db_test', autouse=True)
class ScheduleTest:

  @pytest.fixture(autouse=True)
  def db_test(self):
    yield from db_test_fixture()

  @pytest.fixture
  def schedule(self, db_test):
    s = Schedule(db=db_test)
    s.insert('foo@bar.fake', 'gemini://gemini.foo.fake', 60)
    return s

  @pytest.fixture
  def mock_entry_cls(self):
    with patch('server.models.schedule.RedBeatSchedulerEntry') as cls:
      cls.return_value.key = 'redbeat:run-check-x'
      yield cls

  def test_properties(self, db_test):
    schedule = Schedule(db=db_test)
    assert len(schedule.id_) == 16
    # Creating a UUID from the id will raise exceptions if it's not valid.
    uuid.UUID(bytes=schedule.id_)

  def test_insert(self, db_test, schedule):
    with db_test.cursor() as cursor:
      cursor.execute(
          'SELECT id, email, url, every_secs, first_failure_timestamp FROM schedules'
      )
      data = cursor.fetchall()

    assert 1 == len(data)
    assert (schedule.id_, 'foo@bar.fake', 'gemini://gemini.foo.fake', 60,
            None) == data[0]

  def test_load(self, db_test, schedule):
    with db_test.cursor() as cursor:
      cursor.execute(
          'UPDATE schedules SET email = "foo2@bar.fake", first_failure_timestamp = "2023-01-01" WHERE id = %s',
          (schedule.id_,))

    loaded = Schedule(db_test, id_=schedule.id_)
    assert loaded.load()
    assert 'foo2@bar.fake' == loaded.email
    assert 'gemini://gemini.foo.fake' == loaded.url
    assert 60 == loaded.every_secs
    assert loaded.scheduler_key is None
    assert datetime(2023, 1, 1) == loaded.first_failure_timestamp

  def test_load_missing(self, db_test):
    assert not Schedule(db_test).load()

  def test_from_hex(self, db_test, schedule):
    loaded = Schedule.from_hex(db_test, schedule.id_hex)
    assert schedule.id_ == loaded.id_
    assert 'foo@bar.fake' == loaded.email

  @pytest.mark.parametrize('id_hex', ['not-hex', '', uuid.uuid4().hex])
  def test_from_hex_invalid_or_missing(self, db_test, schedule, id_hex):
    assert Schedule.from_hex(db_test, id_hex) is None

  def test_start(self, db_test, schedule, mock_entry_cls):
    app = MagicMock()
    schedule.set_first_failure_timestamp(datetime(2023, 1, 1))

    schedule.start(app)

    args, kwargs = mock_entry_cls.call_args
    assert f'run-check-{schedule.id_hex}' == args[0]
    assert 'server.worker.check_async' == args[1]
    assert 60 == args[2].run_every.total_seconds()
    assert [schedule.id_hex] == kwargs['args']
    assert app is kwargs['app']
    mock_entry_cls.return_value.save.assert_called_once()

    loaded = Schedule.from_hex(db_test, schedule.id_hex)
    assert loaded.is_running
    assert 'redbeat:run-check-x' == loaded.scheduler_key
    assert loaded.first_failure_timestamp is None

  def test_start_twice_is_noop(self, schedule, mock_entry_cls):
    schedule.start(MagicMock())
    schedule.start(MagicMock())
    assert 1 == mock_entry_cls.call_count

  def test_stop(self, db_test, schedule, mock_entry_cls):
    app = MagicMock()
    schedule.start(app)

    schedule.stop(app)

    mock_entry_cls.from_key.assert_called_once_with('redbeat:run-check-x',
                                                    app=app)
    mock_entry_cls.from_key.return_value.delete.assert_called_once()
    assert not Schedule.from_hex(db_test, schedule.id_hex).is_running

  def test_stop_entry_already_gone(self, db_test, schedule, mock_entry_cls):
    schedule.start(MagicMock())
    mock_entry_cls.from_key.side_effect = KeyError('redbeat:run-check-x')

    schedule.stop(MagicMock())

    assert not Schedule.from_hex(db_test, schedule.id_hex).is_running

  def test_delete(self, db_test, schedule, mock_entry_cls):
    schedule.start(MagicMock())

    schedule.delete(MagicMock())

    mock_entry_cls.from_key.return_value.delete.assert_called_once()
    assert Schedule.from_hex(db_test, schedule.id_hex) is None
