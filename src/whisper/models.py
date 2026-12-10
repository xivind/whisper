from peewee import JSONField, IntegerField, Model, TextField

from whisper.db import UTCDateTime, database


class Note(Model):
    id = TextField(primary_key=True)
    title = TextField(null=True)
    body = TextField()
    author_type = TextField()
    author_name = TextField(null=True)
    color = TextField(default="default")
    created_at = UTCDateTime()
    updated_at = UTCDateTime(index=True)
    deleted_at = UTCDateTime(null=True, index=True)
    version = IntegerField(default=1)
    extra = JSONField(null=True)
    search_text = TextField(default="")

    class Meta:
        database = database
        table_name = "notes"
