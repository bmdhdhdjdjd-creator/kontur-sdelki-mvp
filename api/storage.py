"""Portable model storage. PostgreSQL in deployments, SQLite for local demonstration."""
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine

metadata = MetaData()
users = Table('users', metadata,
    Column('id', String(36), primary_key=True), Column('username', String(80), unique=True, nullable=False),
    Column('password', Text, nullable=False), Column('role', String(20), nullable=False))
sessions = Table('sessions', metadata,
    Column('id', String(64), primary_key=True), Column('user_id', String(36), nullable=False),
    Column('csrf', String(64), nullable=False), Column('expires', Integer, nullable=False))
cases = Table('cases', metadata,
    Column('id', String(36), primary_key=True), Column('owner', String(36), nullable=False, index=True),
    Column('title', String(160), nullable=False), Column('stage', Integer, nullable=False),
    Column('revision', Integer, nullable=False), Column('answers', Text, nullable=False),
    Column('decision', Text), Column('created_at', String(40), nullable=False))
events = Table('events', metadata,
    Column('id', String(36), primary_key=True), Column('case_id', String(36), nullable=False, index=True),
    Column('sequence', Integer, nullable=False), Column('payload', Text, nullable=False),
    Column('previous', String(64), nullable=False), Column('digest', String(64), nullable=False))
documents = Table('documents', metadata,
    Column('id', String(36), primary_key=True), Column('case_id', String(36), nullable=False, index=True),
    Column('name', String(160), nullable=False), Column('mime', String(80), nullable=False),
    Column('size', Integer, nullable=False), Column('digest', String(64), nullable=False),
    Column('created_at', String(40), nullable=False))
attempts = Table('login_attempts', metadata,
    Column('id', String(64), primary_key=True), Column('count', Integer, nullable=False),
    Column('until', Integer, nullable=False))

def connect(url):
    if url.startswith('postgresql://'):
        url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
    engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {}, pool_pre_ping=True)
    metadata.create_all(engine)
    return engine

push_devices = Table('push_devices', metadata,
    Column('account',String(80),primary_key=True),Column('subscription',Text,nullable=False))
push_codes = Table('push_codes',metadata,
    Column('account',String(80),primary_key=True),Column('proof',String(64),nullable=False),
    Column('expires',Integer,nullable=False),Column('tries',Integer,nullable=False))

factors = Table('account_factors', metadata,
    Column('account', String(36), primary_key=True),
    Column('secret', Text, nullable=False),
    Column('counter', Integer, nullable=False),
    Column('verified_session', String(64), nullable=False))

drafts = Table('draft_history', metadata,
    Column('case_id', String(36), primary_key=True),
    Column('digest', String(64), primary_key=True),
    Column('created_at', String(40), nullable=False),
    Column('payload', Text, nullable=False))
