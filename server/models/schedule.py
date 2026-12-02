import uuid

import celery
from redbeat import RedBeatSchedulerEntry
from uuid_extensions import uuid7

CHECK_TASK_NAME = 'server.worker.check_async'


class Schedule:

  def __init__(self, db, id_=None):
    self.db = db
    self.id_ = id_ if id_ is not None else uuid7(as_type='bytes')

  @classmethod
  def from_hex(cls, db, id_hex):
    """Returns the loaded Schedule for id_hex, or None if invalid or missing."""
    try:
      id_ = uuid.UUID(hex=id_hex).bytes
    except ValueError:
      return None
    schedule = cls(db, id_=id_)
    if not schedule.load():
      return None
    return schedule

  @property
  def id_hex(self):
    return uuid.UUID(bytes=self.id_).hex

  @property
  def is_running(self):
    return self.scheduler_key is not None

  def insert(self, email, url, every_secs):
    with self.db.cursor() as cursor:
      cursor.execute(
          'INSERT INTO schedules (id, email, url, every_secs)'
          ' VALUES (%s, %s, %s, %s)', (self.id_, email, url, every_secs))
    self.db.commit()

    self.email = email
    self.url = url
    self.every_secs = every_secs
    self.scheduler_key = None
    self.first_failure_timestamp = None

  def load(self):
    """Loads the row for self.id_. Returns False if it does not exist."""
    with self.db.cursor() as cursor:
      cursor.execute(
          '''SELECT email, url, every_secs, scheduler_key, first_failure_timestamp
             FROM schedules WHERE id = %s''', (self.id_,))
      data = cursor.fetchone()
    if data is None:
      return False
    (self.email, self.url, self.every_secs, self.scheduler_key,
     self.first_failure_timestamp) = data
    return True

  def _update(self, **fields):
    assignments = ', '.join(f'{name} = %s' for name in fields)
    with self.db.cursor() as cursor:
      cursor.execute(f'UPDATE schedules SET {assignments} WHERE id = %s',
                     (*fields.values(), self.id_))
    self.db.commit()
    for name, value in fields.items():
      setattr(self, name, value)

  def set_first_failure_timestamp(self, timestamp):
    self._update(first_failure_timestamp=timestamp)

  def start(self, celery_app):
    if self.is_running:
      return
    entry = RedBeatSchedulerEntry(
        f'run-check-{self.id_hex}',
        CHECK_TASK_NAME,
        celery.schedules.schedule(run_every=self.every_secs),
        args=[self.id_hex],
        app=celery_app)
    entry.save()
    self._update(scheduler_key=entry.key, first_failure_timestamp=None)

  def stop(self, celery_app):
    if not self.is_running:
      return
    try:
      RedBeatSchedulerEntry.from_key(self.scheduler_key, app=celery_app).delete()
    except KeyError:
      # Already gone from Redis (e.g. Redis was flushed); just clear our state.
      pass
    self._update(scheduler_key=None)

  def delete(self, celery_app):
    self.stop(celery_app)
    with self.db.cursor() as cursor:
      cursor.execute('DELETE FROM schedules WHERE id = %s', (self.id_,))
    self.db.commit()
