"""User-scoped organization entitlements on standalone MongoDB.

Admission is one journaled user CAS. Accepted immutable intents never expire or
refund on an uncertain write: recovery materializes the exact organization. The
receipt precedes outbox cleanup; stale contenders read user then receipt before
CAS, and cannot charge a completed operation again. Historical rows stay intact.
"""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid4, uuid5

from bson import BSON
from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern

from job_store import DURABLE

LIMIT = 10
PROTOCOL = 1


def identity(uid, key):
    return str(uuid5(NAMESPACE_URL, json.dumps(['organization-create/1', uid, key]))) if key else str(uuid4())


def valid_account(user):
    """Malformed accounting is a repair condition, never fresh capacity."""
    ids, pending = user.get('organization_ids'), user.get('organization_pending')
    revision, count = user.get('organization_revision'), user.get('organization_pending_count')
    return (user.get('organization_protocol') == PROTOCOL and
            isinstance(revision, int) and not isinstance(revision, bool) and revision >= 0 and
            isinstance(ids, list) and all(isinstance(oid, str) and oid for oid in ids) and
            len(set(ids)) == len(ids) and isinstance(pending, dict) and
            all(oid in ids and value is True for oid, value in pending.items()) and
            isinstance(count, int) and not isinstance(count, bool) and count == len(pending))


def valid_intent(op):
    if not isinstance(op, dict) or op.get('protocol') != PROTOCOL or op.get('status') not in ('prepared', 'committed'):
        return False
    payload = op.get('payload')
    if not isinstance(payload, dict):
        return False
    uid, oid = op.get('user_id'), op.get('id')
    name, members = payload.get('name'), payload.get('members')
    if not isinstance(uid, str) or not uid or not isinstance(oid, str) or not oid or \
            not isinstance(name, str) or name != name.strip() or not 2 <= len(name) <= 120:
        return False
    digest = sha256(json.dumps(['POST /api/orgs', name], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return (op.get('request_hash') == digest and payload.get('id') == oid and
            payload.get('creation_operation') == oid and payload.get('created_by') == uid and
            payload.get('kind') == 'organization' and payload.get('plan') == 'professional' and
            payload.get('authorization_revision') == 0 and isinstance(members, list) and len(members) == 1 and
            isinstance(members[0], dict) and members[0].get('user_id') == uid and
            members[0].get('org_id') == oid and members[0].get('role') == 'owner')


class OrganizationStore:
    def __init__(self, database, maintenance=False):
        self.db = database.with_options(write_concern=DURABLE, read_preference=ReadPreference.PRIMARY,
                                        read_concern=ReadConcern('majority'))
        self.users, self.orgs, self.ops = self.db.users, self.db.organizations, self.db.organization_operations
        self.maintenance, self.cursor = maintenance, None

    def guard(self):
        marker = self.db['_linearopt_recovery'].find_one({'_id':'restore'}, {'state':1})
        if not self.maintenance and marker and marker.get('state') != 'ready':
            raise HTTPException(503, 'Restore recovery has not completed')

    def initialize(self, uid):
        self.guard()
        user = self.users.find_one({'user_id':uid}, {'_id':0})
        if not user:
            raise HTTPException(404, 'Account not found')
        if 'organization_revision' not in user:
            if any(field in user for field in ('organization_protocol', 'organization_ids',
                    'organization_pending', 'organization_pending_count')):
                raise HTTPException(503, 'Account organization accounting requires repair')
            # Indexed one-time migration. Legacy writers MUST be stopped first.
            ids = sorted(o['id'] for o in self.orgs.find({'created_by':uid, 'kind':'organization'}, {'id':1}))
            values = {'organization_protocol':PROTOCOL, 'organization_revision':0,
                      'organization_ids':ids, 'organization_pending':{}, 'organization_pending_count':0}
            if len(BSON.encode({**user, **values})) > 12*1024**2:
                raise HTTPException(503, 'Account organization storage requires maintenance')
            try:
                self.users.update_one({'user_id':uid, 'organization_revision':{'$exists':False}}, {'$set':values})
            except PyMongoError:
                if not self.users.find_one({'user_id':uid, 'organization_revision':{'$exists':True}}):
                    raise
            user = self.users.find_one({'user_id':uid}, {'_id':0})
        if not valid_account(user):
            raise HTTPException(503, 'Account organization accounting requires repair')
        return user

    def prepare(self, uid, name, key):
        self.guard()
        name = name.strip()
        if not 2 <= len(name) <= 120:
            raise HTTPException(422, 'Organization name must contain 2 to 120 characters')
        oid = identity(uid, key)
        digest = sha256(json.dumps(['POST /api/orgs', name], ensure_ascii=False, separators=(',',':')).encode()).hexdigest()
        user = self.initialize(uid)
        existing = self.ops.find_one({'user_id':uid, 'id':oid}, {'_id':0})
        if existing:
            if not valid_intent(existing):
                raise HTTPException(503, 'Organization intent requires compatible recovery')
            if existing['request_hash'] != digest:
                raise HTTPException(409, 'Idempotency key identifies another organization request')
            return existing
        # Avoid unbounded denied receipts at a full account. This is only a cheap
        # rejection; the journaled revision CAS below remains admission authority.
        if len(user['organization_ids']) >= LIMIT:
            raise HTTPException(409, 'Organization limit reached')
        stamp = datetime.now(timezone.utc).isoformat()
        owner = {'id':str(uuid5(NAMESPACE_URL, 'organization-owner/1:'+oid)), 'org_id':oid,
                 'user_id':uid, 'email':user['email'], 'role':'owner', 'created_at':stamp}
        payload = {'id':oid, 'name':name, 'kind':'organization', 'plan':'professional',
                   'created_by':uid, 'created_at':stamp, 'members':[owner], 'authorization_revision':0,
                   'creation_operation':oid}
        op = {'id':oid, 'user_id':uid, 'protocol':PROTOCOL, 'request_hash':digest,
              'status':'prepared', 'payload':payload}
        try:
            self.ops.update_one({'user_id':uid, 'id':oid}, {'$setOnInsert':op}, upsert=True)
        except DuplicateKeyError:
            pass
        except PyMongoError:
            if not self.ops.find_one({'user_id':uid, 'id':oid}):
                raise
        saved = self.ops.find_one({'user_id':uid, 'id':oid}, {'_id':0})
        if not valid_intent(saved):
            raise HTTPException(503, 'Organization intent requires compatible recovery')
        if saved['request_hash'] != digest:
            raise HTTPException(409, 'Idempotency key identifies another organization request')
        return saved

    def reserve(self, op):
        uid, oid = op['user_id'], op['id']
        for _ in range(50):
            user = self.initialize(uid)  # snapshot BEFORE terminal receipt
            saved = self.ops.find_one({'user_id':uid, 'id':oid}, {'status':1})
            if not saved or saved.get('status') not in ('prepared', 'committed'):
                raise HTTPException(503, 'Organization intent requires compatible recovery')
            if saved['status'] == 'committed' or oid in user['organization_pending']:
                return
            if len(user['organization_ids']) >= LIMIT:
                raise HTTPException(409, 'Organization limit reached')
            pending = deepcopy(user['organization_pending']); pending[oid] = True
            if len(BSON.encode({**user, 'organization_pending':pending})) > 12*1024**2:
                raise HTTPException(503, 'Account organization storage requires maintenance')
            try:
                changed = self.users.update_one({'user_id':uid, 'organization_revision':user['organization_revision']}, {
                    '$addToSet':{'organization_ids':oid}, '$set':{'organization_pending':pending},
                    '$inc':{'organization_revision':1, 'organization_pending_count':1}}).matched_count
            except PyMongoError:
                current = self.users.find_one({'user_id':uid}) or {}
                receipt = self.ops.find_one({'user_id':uid, 'id':oid}) or {}
                if oid in current.get('organization_pending', {}) or receipt.get('status') == 'committed':
                    return
                raise
            if changed:
                return
        raise HTTPException(409, 'Organization accounting changed; retry the same key')

    def materialize(self, uid, oid):
        op = self.ops.find_one({'user_id':uid, 'id':oid}, {'_id':0})
        if not valid_intent(op):
            raise HTTPException(503, 'Reserved organization intent requires recovery')
        user = self.initialize(uid)
        if oid not in user['organization_pending']:
            return self.ops.find_one({'user_id':uid, 'id':oid}, {'_id':0})
        if op['status'] == 'prepared':
            try:
                self.orgs.update_one({'id':oid}, {'$setOnInsert':op['payload']}, upsert=True)
            except PyMongoError:
                existing = self.orgs.find_one({'id':oid})
                if not existing or existing.get('creation_operation') != oid or existing.get('created_by') != uid:
                    raise
            current = self.orgs.find_one({'id':oid})
            if not current or current.get('creation_operation') != oid or current.get('created_by') != uid or current.get('kind') != 'organization':
                raise HTTPException(503, 'Organization identity requires operator recovery')
            self.ops.update_one({'user_id':uid, 'id':oid, 'status':'prepared'}, {'$set':{'status':'committed'}})
        self.users.update_one({'user_id':uid, 'organization_pending.'+oid:{'$exists':True}}, {
            '$unset':{'organization_pending.'+oid:''}, '$inc':{'organization_pending_count':-1, 'organization_revision':1}})
        return self.ops.find_one({'user_id':uid, 'id':oid}, {'_id':0})

    def execute(self, uid, name, key=None):
        op = self.prepare(uid, name, key)
        self.reserve(op)
        saved = self.materialize(uid, op['id'])
        if saved['status'] != 'committed':
            raise HTTPException(503, 'Organization outcome unavailable; retry the same key')
        return saved['payload']

    def recover(self, limit=100):
        self.guard()
        query = {'organization_pending_count':{'$gt':0}}
        if self.cursor:
            query['user_id'] = {'$gt':self.cursor}
        users = list(self.users.find(query, {'user_id':1, 'organization_pending':1}).sort('user_id',1).limit(limit))
        self.cursor = users[-1]['user_id'] if users else None
        count = 0
        for user in users:
            for oid in user['organization_pending']:
                self.materialize(user['user_id'], oid); count += 1
        return count


async def recovery_loop(database):
    store = OrganizationStore(database.delegate)
    while True:
        try:
            await asyncio.to_thread(store.recover)
        except (PyMongoError, HTTPException):
            import telemetry
            telemetry.increment('organization_recovery_failure')
            telemetry.safe_event('organization_recovery_pending')
        await asyncio.sleep(2)
