"""Opt-in isolated-test transport observation, not a production API endpoint.

Only finite event names, route categories, counters and timings are retained.
Never serialize HTTP headers, bodies, URLs, MongoDB commands or exception text.
"""
from collections import Counter, deque
import json
import math
import os
from pathlib import Path
import threading
import time

from pymongo import monitoring


def route_category(path):
    if path in ('/api/health', '/api/live', '/api/jobs'):
        return path
    if path.startswith('/api/jobs/'):
        return '/api/jobs/{job_id}/cancel' if path.endswith('/cancel') else '/api/jobs/{job_id}'
    if path.startswith('/api/team/'):
        return '/api/team/{member_id}'
    return '/unclassified'


def exception_category(exc):
    allowed = {'ConnectTimeout', 'ReadTimeout', 'WriteTimeout', 'PoolTimeout', 'ConnectError',
               'ReadError', 'WriteError', 'RemoteProtocolError', 'ConnectionResetError',
               'BrokenPipeError', 'TimeoutError', 'ClientDisconnect', 'CancelledError'}
    name = type(exc).__name__
    return name if name in allowed else 'other'


class PoolObserver(monitoring.ConnectionPoolListener):
    def __init__(self, journal):
        self.journal = journal

    def pool_created(self, event): self.journal.event('db_pool_created')
    def pool_ready(self, event): self.journal.event('db_pool_ready')
    def pool_cleared(self, event): self.journal.event('db_pool_cleared')
    def pool_closed(self, event): self.journal.event('db_pool_closed')
    def connection_created(self, event): self.journal.event('db_connection_created')
    def connection_ready(self, event): self.journal.event('db_connection_ready')
    def connection_closed(self, event): self.journal.event('db_connection_closed')
    def connection_check_out_started(self, event): self.journal.event('db_checkout_started')
    def connection_checked_out(self, event): self.journal.event('db_checked_out')
    def connection_checked_in(self, event): self.journal.event('db_checked_in')
    def connection_check_out_failed(self, event):
        reason = event.reason if event.reason in ('timeout', 'connectionError', 'poolClosed') else 'other'
        self.journal.event('db_checkout_failed', reason=reason)


class ApiJournal:
    def __init__(self, path, observe_pools=False):
        self.path = Path(path)
        if not self.path.is_absolute() or Path(__file__).resolve().parent.parent in self.path.resolve().parents:
            raise ValueError('diagnostic_path_must_be_outside_repository')
        if self.path.parent.stat().st_uid != os.geteuid():
            raise ValueError('diagnostic_directory_not_owned')
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        self.lock = threading.Lock()
        self.events, self.counters = deque(maxlen=128), Counter()
        self.peers, self.connection_sequence = {}, 0
        self.settings = {}
        self.loop_handle = None
        self.loop_max_delay = 0.0
        self.loop_samples = 0
        self.stop_event = threading.Event()
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self._writer, daemon=True)
        self.thread.start()
        self.pool_listener = PoolObserver(self)
        if observe_pools:monitoring.register(self.pool_listener)

    def event(self, name, **values):
        names = {'db_pool_created','db_pool_ready','db_pool_cleared','db_pool_closed',
                 'db_connection_created','db_connection_ready','db_connection_closed','db_checkout_started',
                 'db_checked_out','db_checked_in','db_checkout_failed','http_opened','http_closed',
                 'http_keepalive_expired','request_started','request_failed','request_completed'}
        if name not in names or not set(values) <= {'attempt','connection','route','method','failure','reason','status','duration_seconds'}:
            raise ValueError('private_diagnostic_field_rejected')
        for key,value in values.items():
            if key=='route' and value not in {'/api/health','/api/live','/api/jobs','/api/jobs/{job_id}',
                    '/api/jobs/{job_id}/cancel','/api/team/{member_id}','/unclassified'}:
                raise ValueError('private_diagnostic_route_rejected')
            if key=='method' and value not in {'GET','POST','PATCH','other'}:raise ValueError('private_method_rejected')
            if key in ('failure','reason') and value not in {'ConnectTimeout','ReadTimeout','WriteTimeout','PoolTimeout',
                    'ConnectError','ReadError','WriteError','RemoteProtocolError','ConnectionResetError','BrokenPipeError',
                    'TimeoutError','ClientDisconnect','CancelledError','other','timeout','connectionError','poolClosed','peer_or_normal_close'}:
                raise ValueError('private_exception_rejected')
            if key in ('attempt','connection','status','duration_seconds') and value is not None and (
                    isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0):
                raise ValueError('invalid_diagnostic_measurement')
        with self.lock:
            self.counters[name] += 1
            self.events.append({'event': name, 'monotonic_seconds': round(time.monotonic(), 6), **values})

    def protocol(self, base):
        journal = self
        class ObservedProtocol(base):
            def connection_made(self, transport):
                super().connection_made(transport)
                with journal.lock:
                    journal.connection_sequence += 1
                    self.observed_connection = journal.connection_sequence
                    journal.peers[self.client] = self.observed_connection
                journal.event('http_opened', connection=self.observed_connection)

            def connection_lost(self, exc):
                journal.event('http_closed', connection=self.observed_connection,
                              reason='peer_or_normal_close' if exc is None else exception_category(exc))
                with journal.lock:
                    journal.peers.pop(self.client, None)
                super().connection_lost(exc)

            def timeout_keep_alive_handler(self):
                if not self.transport.is_closing():
                    journal.event('http_keepalive_expired', connection=self.observed_connection)
                super().timeout_keep_alive_handler()
        return ObservedProtocol

    def middleware(self):
        journal = self
        async def observe(request, call_next):
            if journal.loop_handle is None:
                import asyncio
                journal.monitor_loop(asyncio.get_running_loop())
            raw = request.headers.get('x-soak-attempt', '')
            attempt = int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 10 else None
            peer = (request.client.host, request.client.port) if request.client else None
            with journal.lock:
                connection = journal.peers.get(peer)
            start = time.monotonic()
            fields = {'attempt': attempt, 'connection': connection, 'route': route_category(request.url.path),
                      'method': request.method if request.method in ('GET', 'POST', 'PATCH') else 'other'}
            journal.event('request_started', **fields)
            try:
                response = await call_next(request)
            except BaseException as exc:
                journal.event('request_failed', **fields, failure=exception_category(exc),
                              duration_seconds=round(time.monotonic() - start, 6))
                raise
            journal.event('request_completed', **fields, status=response.status_code,
                          duration_seconds=round(time.monotonic() - start, 6))
            return response
        return observe

    def monitor_loop(self, loop, interval=.1):
        """Read-only scheduler evidence; no request timeout or retry changes."""
        if not .01<=interval<=1:raise ValueError('invalid_observation_interval')
        expected=time.monotonic()+interval
        def beat():
            nonlocal expected
            now=time.monotonic()
            with self.lock:
                self.loop_samples+=1
                self.loop_max_delay=max(self.loop_max_delay,max(0,now-expected))
            expected=now+interval
            if not self.stop_event.is_set():self.loop_handle=loop.call_later(interval,beat)
        self.loop_handle=loop.call_later(interval,beat)

    def snapshot(self):
        import telemetry
        with self.lock:
            value = {'counters': dict(self.counters), 'recent_events': list(self.events),
                     'open_http_connections': len(self.peers),
                     'event_loop_samples':self.loop_samples,
                     'event_loop_max_delay_seconds':round(self.loop_max_delay,6)}
        value.update(monotonic_seconds=round(time.monotonic(), 6),
                     uptime_seconds=round(time.monotonic() - self.started, 6),
                     operational_events=telemetry.snapshot()['events'])
        value['settings'] = dict(self.settings)
        return value

    def _save(self):
        tmp = self.path.with_name(self.path.name + '.next')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as out:
            json.dump(self.snapshot(), out)
        os.replace(tmp, self.path)

    def _writer(self):
        while not self.stop_event.wait(.1):
            self._save()

    def close(self):
        self.stop_event.set()
        if self.loop_handle is not None:self.loop_handle.cancel()
        self.thread.join(timeout=2)
        self._save()


def read_journal(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {'unavailable': True}


def process_snapshot(process):
    code = process.poll()
    result = {'alive': code is None, 'exit_code': code, 'rss_bytes': 0, 'cpu_seconds': 0}
    try:
        tail = Path(f'/proc/{process.pid}/stat').read_text().rsplit(')', 1)[1].split()
        result.update(rss_bytes=int(tail[21])*os.sysconf('SC_PAGE_SIZE'),
                      cpu_seconds=round((int(tail[11])+int(tail[12]))/os.sysconf('SC_CLK_TCK'),6))
    except (OSError, ValueError, IndexError):
        pass
    return result


class ResourceSampler:
    """Read-only sampling of the actual shared cgroup and owned processes."""
    def __init__(self, servers, workers):
        self.servers,self.workers=servers,workers
        self.lock=threading.Lock();self.stop_event=threading.Event()
        self.started=time.monotonic();self.last={};self.first_cpu=None;self.last_cpu=None
        self.peaks=Counter();self.samples=0
        self.previous_sample=None
        self.sample()
        self.thread=threading.Thread(target=self._run,daemon=True);self.thread.start()

    def sample(self):
        from worker_resources import capacity,pressure,process_cgroup
        cap=capacity();group=process_cgroup()
        cpu={}
        try:cpu={k:int(v) for k,v in (line.split() for line in (group/'cpu.stat').read_text().splitlines())}
        except (OSError,ValueError):pass
        value={'monotonic_seconds':round(time.monotonic(),6),'memory_limit_bytes':cap.memory_bytes,
               'memory_current_bytes':cap.current_bytes,'memory_available_bytes':cap.available_bytes,
               'cpu_units':cap.cpu_units,'reliable':cap.reliable,'pressure':pressure(),
               'cpu_usage_usec':cpu.get('usage_usec'),'cpu_throttled_periods':cpu.get('nr_throttled'),
               'api':[process_snapshot(p) for p,_ in list(self.servers)],
               'worker':[process_snapshot(p) for p in list(self.workers)]}
        with self.lock:
            if self.previous_sample is not None:
                self.peaks['sampler_gap_seconds']=max(self.peaks['sampler_gap_seconds'],
                    round(value['monotonic_seconds']-self.previous_sample,6))
            self.previous_sample=value['monotonic_seconds']
            self.samples+=1;self.last=value
            self.peaks['cgroup_memory_bytes']=max(self.peaks['cgroup_memory_bytes'],cap.current_bytes)
            for kind in ('api','worker'):
                self.peaks[kind+'_rss_bytes']=max([self.peaks[kind+'_rss_bytes'],*[p['rss_bytes'] for p in value[kind]]])
            for k,v in value['pressure'].items():self.peaks[k]=max(self.peaks[k],v)
            if self.first_cpu is None:self.first_cpu=cpu.get('usage_usec')
            self.last_cpu=cpu.get('usage_usec')
        return value

    def _run(self):
        while not self.stop_event.wait(.5):self.sample()

    def snapshot(self):
        return self.sample()

    def summary(self):
        self.sample()
        with self.lock:
            duration=time.monotonic()-self.started
            cpu=None if self.first_cpu is None or self.last_cpu is None else (self.last_cpu-self.first_cpu)/1e6
            return {'samples':self.samples,'sample_interval_seconds':.5,'peaks':dict(self.peaks),
                    'last':dict(self.last),'cgroup_cpu_seconds':cpu,
                    'cgroup_average_cpu_cores':cpu/duration if cpu is not None and duration else None}

    def close(self):
        self.stop_event.set();self.thread.join(timeout=2)


def client_policy(server_keepalive_seconds=5.0):
    if not .01<=server_keepalive_seconds<=5:
        raise ValueError('invalid_isolated_server_lease')
    return {'timeout_seconds':10.0,'max_connections':100,'max_keepalive_connections':20,
            'keepalive_expiry_seconds':min(1.0,server_keepalive_seconds/4),'automatic_transport_retries':0}


def http_client(server_keepalive_seconds=5.0):
    import httpx
    p=client_policy(server_keepalive_seconds)
    return httpx.Client(timeout=p['timeout_seconds'],limits=httpx.Limits(max_connections=p['max_connections'],
        max_keepalive_connections=p['max_keepalive_connections'],keepalive_expiry=p['keepalive_expiry_seconds']))


TRACE_EVENTS=frozenset({'connection.connect_tcp.started','connection.connect_tcp.complete','connection.connect_tcp.failed',
    'http11.send_request_headers.started','http11.send_request_headers.complete','http11.send_request_headers.failed',
    'http11.send_request_body.started','http11.send_request_body.complete','http11.send_request_body.failed',
    'http11.receive_response_headers.started','http11.receive_response_headers.complete','http11.receive_response_headers.failed',
    'http11.receive_response_body.complete','http11.receive_response_body.failed','http11.response_closed.complete'})


class HttpObserver:
    """Observe every failed attempt; no exception is retried or reclassified."""
    def __init__(self,client,servers,workers,gate,journals,sampler,database=None,scheduler=None):
        self.client,self.servers,self.workers,self.gate=client,servers,workers,gate
        self.journals,self.sampler=journals,sampler
        self.database=database
        self.scheduler=scheduler
        self.lock=threading.Lock();self.sequence=0

    def context(self):
        result={'processes_and_resources':self.sampler.snapshot(),'database_proxy':self.gate.snapshot(),
                'api_journals':[read_journal(p) for p in self.journals]}
        if self.scheduler is not None:result['scheduler_witness']=self.scheduler.snapshot()
        if self.database is not None:
            import telemetry
            fields=('claim_success','claim_conflict','lease_renewal_failure','recovered','retry_exhausted',
                    'running','processed','capacity_deferred')
            counters=Counter();events=Counter()
            try:
                for row in self.database.worker_telemetry.find({}, {'_id':0,'operational_signals.events':1,**{k:1 for k in fields}}):
                    for k in fields:
                        if isinstance(row.get(k),int) and not isinstance(row[k],bool):counters[k]+=row[k]
                    for k,v in row.get('operational_signals',{}).get('events',{}).items():
                        if k in telemetry.EVENTS and isinstance(v,int) and not isinstance(v,bool):events[k]+=v
                result['worker_operational_counters']={'metrics':dict(counters),'events':dict(events)}
            except Exception:result['worker_operational_counters_unavailable']=True
        return result

    def request(self,method,path,headers,body=None,replica=0,phase='healthy',pause_before_headers=0):
        import httpx
        with self.lock:self.sequence+=1;attempt=self.sequence
        trace=[];started=time.monotonic()
        if not 0<=pause_before_headers<=.5:raise ValueError('invalid_controlled_pause')
        def observe(name,info):
            # info contains raw headers/URLs/exception text: NEVER serialize it.
            if name in TRACE_EVENTS and len(trace)<24:
                trace.append({'event':name,'elapsed_seconds':round(time.monotonic()-started,6)})
            if name=='http11.send_request_headers.started' and pause_before_headers:
                time.sleep(pause_before_headers)
        metadata={'attempt':attempt,'phase':phase,'method':method if method in ('GET','POST','PATCH') else 'other',
                  'route':route_category(path),'api_slot':replica%len(self.servers),
                  'started_monotonic_seconds':round(started,6)}
        if pause_before_headers:metadata['controlled_checkout_pause_seconds']=pause_before_headers
        if phase not in {'healthy','idempotent_replay','cancellation','database_outage','authorization_change',
                         'authorization_denial','tenant_denial','controlled_keepalive','controlled_api_exit','controlled_ack_loss'}:
            metadata['phase']='other'
        h={**headers,'X-Soak-Attempt':str(attempt)}
        try:
            response=self.client.request(method,self.servers[replica%len(self.servers)][1]+path,
                headers=h,json=body,extensions={'trace':observe})
        except httpx.HTTPError as exc:
            metadata.update(failure=exception_category(exc),duration_seconds=round(time.monotonic()-started,6),trace=trace)
            # The failed-attempt duration excludes this bounded diagnostic flush.
            time.sleep(.12)
            metadata.update(self.context())
            return None,metadata
        metadata.update(status=response.status_code,duration_seconds=round(time.monotonic()-started,6))
        return response,metadata


def quantiles(values):
    values=sorted(values)
    if not values:return {'count':0,'p50':None,'p95':None,'p99':None,'max':None}
    def q(p):return values[max(0,math.ceil(p*len(values))-1)]
    return {'count':len(values),'p50':q(.5),'p95':q(.95),'p99':q(.99),'max':values[-1]}
