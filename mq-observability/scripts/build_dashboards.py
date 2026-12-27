#!/usr/bin/env python3
"""Generate classic Grafana JSON; no network or third-party plugins."""
import json
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DS = {"type": "prometheus", "uid": "${DS_PROMETHEUS}"}
C = 'cluster=~"${cluster:regex}"'
Q = C + ',qmgr=~"${qmgr:regex}"'
N = C + ',node=~"${node:regex}"'
A = 'job="ibmmq",'+Q
L = 'mq:qm_exporter_live{'+Q+'}'
G = 'mq:qm_observer_ok{'+Q+'}'
BASE = ROOT / "dashboards"
BASE.mkdir(exist_ok=True)
STATE = {0:("NO ACTIVE OBSERVED","red"),1:("ACTIVE + SCRAPE OK","green"),2:("UNKNOWN","orange"),3:("ACTIVE / EXPORTER DOWN","red"),4:("MULTIPLE ACTIVE REPORTS","red"),5:("ACTIVE / PARTIAL OBSERVATION","yellow")}
def m(name, labels=A): return name+'{'+labels+'}'
def live(expr): return '('+expr+') and on(cluster,node,qmgr) '+L
def rate(name,labels=A): return 'rate('+m(name,labels)+'[$__rate_interval])'
def native(name): return '('+m('mq_nativeha_'+name,'job="node",'+Q)+') and on(cluster,node,qmgr) '+G
def rec(name, labels=Q): return m('mq:'+name,labels)
def count_state(condition): return 'count('+rec('qm_state')+' '+condition+') or (0 * count('+rec('expected_qmgr')+'))'
def obj_metric(name): return m(name,A+',queue=~"${queue:regex}"')
def obj_rate(name): return 'rate('+obj_metric(name)+'[$__rate_interval])'
def ch(name): return m(name,A+',channel=~"${channel:regex}"')
LEG='{{cluster}} / {{qmgr}} / {{node}}'
QL=LEG+' / {{queue}}'
CL=LEG+' / {{channel}} / {{connname}} / {{jobname}}'
HL='{{cluster}} / {{node}}'
NL=LEG+' / {{nha}}'
def qvar(name,query,regex='',multi=True):
    return {"name":name,"label":name.upper() if name=="qmgr" else name.title(),"type":"query","datasource":DS,"query":query,"definition":query,"regex":regex,"refresh":2,"sort":1,"multi":multi,"includeAll":multi,"allValue":".*" if multi else None,"current":{"text":"All","value":"$__all"} if multi else {},"options":[],"hide":0,"skipUrlSync":False}
def custom(name,values,default):
    return {"name":name,"label":name.replace('_',' ').title(),"type":"custom","query":",".join(values),"current":{"text":default,"value":default},"options":[{"text":v,"value":v,"selected":v==default} for v in values]}
def variables(extra=()):
    v=[{"name":"DS_PROMETHEUS","label":"Prometheus","type":"datasource","query":"prometheus","refresh":1,"current":{},"options":[]},
       qvar("cluster",'query_result(mq:expected_node_count > 0)',r'/cluster="([^"]+)"/'),
       qvar("qmgr",'query_result(mq:expected_qmgr{'+C+'} == 1)',r'/qmgr="([^"]+)"/'),
       qvar("node",'query_result(mq:expected_node{'+C+'} == 1)',r'/node="([^"]+)"/')]
    for x in extra:
        if x=="queue": v.append(qvar(x,'label_values(ibmmq_queue_depth{'+A+'},queue)'))
        elif x=="channel": v.append(qvar(x,'label_values(ibmmq_channel_status{'+A+'},channel)'))
        elif x=="history": v.append(custom('history',['6h','24h','7d','15d'],'24h'))
        elif x=="top": v.append(custom('top',['10','20','50','100'],'20'))
        elif x=="dlq": v.append({"name":"dlq","label":"Approved DLQ regex","type":"textbox","query":"^$","current":{"text":"^$","value":"^$"},"options":[]})
        elif x=="metric":
            v.append(qvar(x,'label_values({__name__=~"ibmmq_.*|go_.*|process_.*|promhttp_.*",job="ibmmq",'+Q+'},__name__)',multi=False))
    return v
class Dash:
    def __init__(self,num,title,desc,extra=()):
        self.uid='ibmmq-'+num; self.title='IBM MQ | '+title; self.desc=desc; self.v=variables(extra); self.panels=[]; self.y=0; self.x=0; self.h=0
    def add(self,title,exprs=None,*,kind="timeseries",unit="short",width=12,height=8,desc="",legend=LEG, thresholds=None, mappings=None, minv=None,maxv=None):
        if self.x+width>24:
            self.y+=self.h; self.x=0; self.h=0
        defaults={"unit":unit,"color":{"mode":"palette-classic"},"noValue":"No data"}
        if thresholds:
            defaults["thresholds"]={"mode":"absolute","steps":[{"color":color,"value":value} for value,color in thresholds]}
        if mappings: defaults["mappings"]=[{"type":"value","options":{str(k):{"text":t,"color":c,"index":k} for k,(t,c) in mappings.items()}}]
        if minv is not None: defaults["min"]=minv
        if maxv is not None: defaults["max"]=maxv
        p={"id":len(self.panels)+1,"type":kind,"title":title,"description":desc,"gridPos":{"x":self.x,"y":self.y,"w":width,"h":height},"datasource":DS,"fieldConfig":{"defaults":defaults,"overrides":[]},"targets":[],"options":{}}
        self.x+=width; self.h=max(self.h,height)
        if kind=="text":
            p["options"]={"mode":"markdown","content":desc}; p.pop("datasource")
        elif kind=="stat":
            defaults["color"]={"mode":"thresholds"}
            p["options"]={"colorMode":"value","graphMode":"none","justifyMode":"auto","orientation":"auto","textMode":"auto","reduceOptions":{"calcs":["lastNotNull"],"fields":"","values":False},"wideLayout":True}
        elif kind=="state-timeline":
            defaults["color"]={"mode":"thresholds"}
            p["options"]={"mergeValues":True,"showValue":"auto","rowHeight":0.85,"legend":{"displayMode":"list","placement":"bottom","showLegend":True},"tooltip":{"mode":"single"}}
        elif kind=="table":
            p["options"]={"showHeader":True,"cellHeight":"sm","sortBy":[{"displayName":"Value","desc":True}]}
            if mappings or thresholds: defaults["custom"]={"cellOptions":{"type":"color-text"}}
        else:
            defaults["custom"]={"drawStyle":"line","lineInterpolation":"linear","lineWidth":1,"fillOpacity":8,"showPoints":"never","spanNulls":False,"stacking":{"mode":"none","group":"A"},"axisPlacement":"auto","axisLabel":"","scaleDistribution":{"type":"linear"},"hideFrom":{"legend":False,"tooltip":False,"viz":False}}
            p["options"]={"legend":{"displayMode":"table","placement":"bottom","calcs":["lastNotNull","max"]},"tooltip":{"mode":"multi","sort":"desc"}}
        if exprs:
            if isinstance(exprs,str): exprs=[(exprs,legend)]
            for i,(exp,leg) in enumerate(exprs):
                p["targets"].append({"refId":chr(65+i),"expr":exp,"legendFormat":leg,"datasource":DS,"editorMode":"code","instant":kind in ("stat","table"),"range":kind not in ("stat","table"),"format":"table" if kind=="table" else "time_series"})
        self.panels.append(p)
    def row(self,title,text):
        self.add(title,kind="text",width=24,height=3,desc=text)
    def save(self):
        d={"id":None,"uid":self.uid,"title":self.title,"description":self.desc,"tags":["IBM MQ","Native HA","Production operations"],"timezone":"browser","schemaVersion":39,"version":1,"editable":True,"refresh":"30s","time":{"from":"now-6h","to":"now"},"timepicker":{"refresh_intervals":["30s","1m","5m","15m"],"time_options":["1h","6h","24h","7d","15d"]},"templating":{"list":self.v},"annotations":{"list":[]},"links":[{"title":"MQ dashboards","type":"dashboards","tags":["IBM MQ"],"asDropdown":True,"includeVars":True,"keepTime":True,"targetBlank":False}],"panels":self.panels}
        (BASE/(self.uid+".json")).write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n")
        return len(self.panels)
total=0
green=[(None,"red"),(1,"green")]
d=Dash("01-fleet","01 • Fleet & availability","All expected QMs, including vanished targets. Select a fleet-wide datasource; the roster is independent of MQ hosts.")
d.row("Operations overview","**Expected inventory → fresh Native HA observations → active exporter.** State is based on independent roster and telemetry, not a synthetic application transaction. The Node filter is intentionally ignored on fleet status to prevent false outages.")
d.add("Roster available",'min(mq_roster_valid{job="mq-roster"})',kind="stat",width=4,height=4,thresholds=green)
d.add("Expected QMs",'count('+rec('expected_qmgr')+')',kind="stat",width=4,height=4)
d.add("Active + scrape OK",count_state("== 1"),kind="stat",width=4,height=4,thresholds=[(None,"green")])
d.add("No active observed",count_state("== 0"),kind="stat",width=4,height=4,thresholds=[(None,"green"),(1,"red")])
d.add("Unknown / degraded",count_state("== 2 or "+rec('qm_state')+" == 5"),kind="stat",width=4,height=4,thresholds=[(None,"green"),(1,"orange")])
d.add("Exporter down / multiple active",count_state("== 3 or "+rec('qm_state')+" == 4"),kind="stat",width=4,height=4,thresholds=[(None,"green"),(1,"red")])
d.add("Each expected queue manager",rec('qm_state'),kind="table",width=12,height=10,mappings=STATE,desc="0 no active observed with all observers; 2 unknown. 5 partial observation. A missing row indicates roster/rule failure.")
d.add("Active MQ placement",rec('qm_active'),kind="table",width=12,height=10,mappings={1:("ACTIVE","green")},desc="One row per fresh observed active and node.")
d.add("QM state timeline",rec('qm_state'),kind="state-timeline",width=24,height=8,legend='{{cluster}} / {{qmgr}}',minv=0,maxv=5,mappings=STATE,desc="See state table for codes; gaps are unknown.")
d.add("Fresh observer count",rec('qm_observers'),legend='{{cluster}} / {{qmgr}}',minv=0)
d.add("Active / exporter cardinality",[(rec('qm_active_count'),'Active {{qmgr}}'),(rec('qm_exporter_count'),'Exporter {{qmgr}}'),(rec('qm_target_count'),'Reachable {{qmgr}}')],minv=0)
d.add("Upstream Prometheus sources",rec('node_source_up',N),kind="table",mappings={0:("DOWN","red"),1:("UP","green")})
d.add("Active alerts",m('ALERTS',C+',alertstate="firing"'),kind="table",desc="Central Prometheus alert rules. Delivery requires Alertmanager.")
total+=d.save()
d=Dash("02-traffic","02 • Traffic & queue managers","Message throughput, connections, MQI errors and transactions.",["history"])
d.row("Workload","Counters are rated before grouping. Series retain node identity across failover. Exporter observations can have scrape gaps and reset after restart.")
for title,name,unit in [
("PUT operations / second","ibmmq_qmgr_interval_mqput_mqput1_total_count","ops"),("Destructive GET operations / second","ibmmq_qmgr_interval_destructive_get_total_count","ops"),
("PUT bytes / second","ibmmq_qmgr_interval_mqput_mqput1_total_bytes","Bps"),("GET bytes / second","ibmmq_qmgr_interval_destructive_get_total_bytes","Bps")]:
    d.add(title,live(rate(name)),unit=unit)
d.add("Persistent and non-persistent PUT rate",[(live(rate('ibmmq_qmgr_persistent_message_mqput_count')),'Persistent PUT '+LEG),(live(rate('ibmmq_qmgr_non_persistent_message_mqput_count')),'Nonpersistent PUT '+LEG),(live(rate('ibmmq_qmgr_persistent_message_mqput1_count')),'Persistent PUT1 '+LEG),(live(rate('ibmmq_qmgr_non_persistent_message_mqput1_count')),'Nonpersistent PUT1 '+LEG)],unit="ops")
d.add("Persistent vs nonpersistent GET rate",[(live(rate('ibmmq_qmgr_persistent_message_destructive_get_count')),'Persistent '+LEG),(live(rate('ibmmq_qmgr_non_persistent_message_destructive_get_count')),'Nonpersistent '+LEG)],unit="ops")
d.add("Connections",live(m('ibmmq_qmgr_connection_count')))
d.add("Connection high-water mark",live(m('ibmmq_qmgr_concurrent_connections_high_water_mark')))
d.add("Commit / rollback rate",[(live(rate('ibmmq_qmgr_commit_count')),'Commit '+LEG),(live(rate('ibmmq_qmgr_rollback_count')),'Rollback '+LEG)],unit="ops")

d.add("MQI failure rate by operation",[(live(rate('ibmmq_qmgr_failed_'+op+'_count')) ,op+' '+LEG) for op in ['mqconn_mqconnx','mqopen','mqput','mqput1','mqget','mqclose','mqinq','mqset','mqcb','mqsubrq']],unit="ops",width=24)
d.add("Expired messages / second",live(rate('ibmmq_qmgr_expired_message_count')),unit="ops")
d.add("Purged queue count / second",live(rate('ibmmq_qmgr_purged_queue_count')),unit="ops")
d.add("Listeners and services",[(live(m('ibmmq_qmgr_active_listeners')),'Listeners '+LEG),(live(m('ibmmq_qmgr_active_services')),'Services '+LEG)])
d.add("QM status / command server / channel initiator",[(live(m('ibmmq_qmgr_status')),'QM '+LEG),(live(m('ibmmq_qmgr_command_server_status')),'Command server '+LEG),(live(m('ibmmq_qmgr_channel_initiator_status')),'Initiator '+LEG)],desc="Raw vendor state codes. No guessed numeric status mappings.")
d.add("QM uptime (reported)",live(m('ibmmq_qmgr_uptime')),desc="Verify native unit against sample; display raw.")
d.add("Last observed PUT activity (approx.)",'1000 * max_over_time('+rec('qmgr_put_observed_timestamp_seconds')+'[$history])',kind="table",unit="dateTimeAsIso",desc="Time at which a positive counter delta was observed, not MQ message timestamp; can lag/overstate by the observation window. No value means no observation in history.")
d.add("Last recorded MQ PUT by QM (optional)",'1000 * max by(cluster,qmgr) (max_over_time(mq_queue_last_put_timestamp_seconds{'+Q+'}[$history]))',kind="table",unit="dateTimeAsIso",desc="Latest known MQ-reported time across collected queues. Requires QSTATUS metadata collector; not an application transaction probe.")
total+=d.save()
d=Dash("03-queues","03 • Queues & message flow","Queue depth, capacity, consumer pressure, message age and last activity.",["queue","top","history","dlq"])
d.row("Queue operations","Top-N over the selected QMs for readability. Queue filters are dynamic. System/DLQ coverage follows exporter selection (SYSTEM.* and AMQ.* can be excluded).")
for title,ex,unit in [
("Deepest queues",live(obj_metric('ibmmq_queue_depth')),"short"),
("Highest queue fill %",rec('queue_fill_percent',Q+',queue=~"${queue:regex}"'),"percent"),
("Oldest message age",live(obj_metric('ibmmq_queue_oldest_message_age')),"s"),
("Uncommitted messages",live(obj_metric('ibmmq_queue_uncommitted_messages')),"short"),
("Input handles",live(obj_metric('ibmmq_queue_input_handles')),"short"),
("Queue file size (reported)",live(obj_metric('ibmmq_queue_qfile_current_size')),"short")]:
    d.add(title,'topk($top,'+ex+')',kind="table",unit=unit,desc="Top selected queues; no data is not zero.")
for title,name,unit,counter in [
("Queue depth trend","ibmmq_queue_depth","short",False),("Capacity limit","ibmmq_queue_attribute_max_depth","short",False),
("PUT rate per queue","ibmmq_queue_mqput_mqput1_count","ops",True),("GET rate per queue","ibmmq_queue_mqget_count","ops",True),
("PUT byte rate","ibmmq_queue_mqput_bytes","Bps",True),("GET byte rate","ibmmq_queue_mqget_bytes","Bps",True),
("Oldest message age","ibmmq_queue_oldest_message_age","s",False),("Average queue residence time","ibmmq_queue_average_queue_time_seconds","s",False),
("Queue time short / long (reported)","ibmmq_queue_qtime_short","short",False),("Queue time long (reported)","ibmmq_queue_qtime_long","short",False),
("Open input handles","ibmmq_queue_input_handles","short",False),("Open output handles","ibmmq_queue_output_handles","short",False),
("Browse handles","ibmmq_queue_browse_handles","short",False),("Publish handles","ibmmq_queue_publish_handles","short",False),
("Uncommitted messages","ibmmq_queue_uncommitted_messages","short",False),("Lock contention (reported %)","ibmmq_queue_lock_contention_percentage","short",False),
("Expired messages rate","ibmmq_queue_expired_messages","ops",True),("Purged count rate","ibmmq_queue_purged_count","ops",True),
("Rolled back PUTs / s","ibmmq_queue_rolled_back_mqput_count","ops",True),("Rolled back GETs / s","ibmmq_queue_rolled_back_mqget_count","ops",True),
("Truncated destructive GET errors / s","ibmmq_queue_destructive_mqget_fails_with_mqrc_truncated_msg_failed","ops",True),("No-message GET returns / s","ibmmq_queue_destructive_mqget_fails_with_mqrc_no_msg_available","ops",True)]:
    d.add(title,'topk($top,'+live(obj_rate(name) if counter else obj_metric(name))+')',unit=unit,legend=QL,desc="No-message return can be normal application polling." if 'No-message' in title else "Top-N evaluated per time step; refine queue filter for stable series.")
d.add("Approved dead-letter queue depth",live(m("ibmmq_queue_depth",A+',queue=~"${dlq:raw}"')),kind="table",width=24,desc="Enter the approved DLQ regex; default matches no named queue. Include the DLQ in the MQ exporter selection. Missing does not mean empty.")
d.add("Queue fill % trend",'topk($top,'+rec('queue_fill_percent',Q+',queue=~"${queue:regex}"')+')',legend=QL,unit="percent",minv=0)
d.add("Backlog with zero input handles",live('('+obj_metric('ibmmq_queue_depth')+' > 0) and on(cluster,node,qmgr,queue) ('+obj_metric('ibmmq_queue_input_handles')+' == 0)'),kind="table",desc="Review the intended queue usage; transmission or workflow queues can legitimately have no open consumer.")
d.add("Last observed PUT per queue (approx.)",'1000 * max_over_time('+rec('queue_put_observed_timestamp_seconds',Q+',queue=~"${queue:regex}"')+'[$history])',kind="table",unit="dateTimeAsIso",width=24,desc="Counter change observation time. No payload, no exact MQ PUT timestamp. History variable controls search window.")
d.add("Last recorded MQ PUT (optional QSTATUS collector)",'1000 * max by(cluster,qmgr,queue) (max_over_time(mq_queue_last_put_timestamp_seconds{'+Q+',queue=~"${queue:regex}"}[$history]))',kind="table",unit="dateTimeAsIso",width=12,desc="Requires optional read-only QSTATUS collector. Last known since queue manager start; missing means unknown.")
d.add("Last destructive GET (optional QSTATUS collector)",'1000 * max by(cluster,qmgr,queue) (max_over_time(mq_queue_last_get_timestamp_seconds{'+Q+',queue=~"${queue:regex}"}[$history]))',kind="table",unit="dateTimeAsIso",width=12,desc="Requires optional collector; browse does not count.")
total+=d.save()
d=Dash("04-native-ha","04 • Native HA & recovery","Fresh role, quorum, replica synchronization, backlog and replication performance.")
d.row("Native HA","Role/quorum come from per-node collector even on replicas. Exporter replication metrics are reported by current Active; nha identifies replica or HA group.")
for title,metric,unit,map_ in [
("Fresh Active role","active","short",{0:("NON-ACTIVE","blue"),1:("ACTIVE","green")}),
("Quorum members","quorum_members","short",None),
("In sync","in_sync","short",{0:("OUT OF SYNC","red"),1:("IN SYNC","green")}),
("Normal health","normal","short",{0:("NOT NORMAL","red"),1:("NORMAL","green")})]:
    d.add(title,native(metric),kind="table",unit=unit,mappings=map_)
d.add("Observer age in seconds",'time() - '+m('mq_nativeha_last_collection_timestamp_seconds','job="node",'+Q),unit="s",legend=LEG)
d.add("Collector success",m('mq_nativeha_collection_success','job="node",'+Q),kind="table",mappings={0:("FAILED","red"),1:("OK","green")})
for title,name,unit,counter in [
("Replication backlog","ibmmq_nha_backlog_bytes","bytes",False),("Average backlog","ibmmq_nha_backlog_average_bytes","bytes",False),
("Long-term average backlog","ibmmq_nha_backlog_long_term_average_bytes","bytes",False),("Network round trip (reported)","ibmmq_nha_average_network_round_trip_time","short",False),
("Synchronous log throughput","ibmmq_nha_synchronous_log_sent_bytes","Bps",True),("Catch-up log throughput","ibmmq_nha_catch_up_log_sent_bytes","Bps",True),
("Catch-up time (reported %)","ibmmq_nha_catch_up_time_percentage","short",False),("Throttling time (reported %)","ibmmq_nha_throttling_time_percentage","short",False),
("Log write latency","ibmmq_nha_log_write_latency_seconds","s",False),("Average acknowledgement latency (reported)","ibmmq_nha_log_write_average_acknowledgement_latency","short",False),
("Log write size","ibmmq_nha_log_write_size_bytes","bytes",False),("Acknowledged LSN (raw; precision limited)","ibmmq_nha_acknowledged_log_sequence_number","short",False),
("Replica QM filesystem free (reported %)","ibmmq_nha_queue_manager_file_system_free_space_percentage","short",False),("Replica FDC file count","ibmmq_nha_mq_fdc_file_count","short",False)]:
    d.add(title,live(rate(name) if counter else m(name)),unit=unit,legend=NL,desc="Reported units/scale need validation against live exporter where not explicit; LSN raw numeric value may lose integer precision.")
d.add("Compressed and uncompressed sync traffic",[(live(rate('ibmmq_nha_synchronous_compressed_log_sent_bytes')),'Compressed '+NL),(live(rate('ibmmq_nha_synchronous_uncompressed_log_sent_bytes')),'Uncompressed '+NL)],unit="Bps")
d.add("Compressed and uncompressed catch-up traffic",[(live(rate('ibmmq_nha_catch_up_compressed_log_sent_bytes')),'Compressed '+NL),(live(rate('ibmmq_nha_catch_up_uncompressed_log_sent_bytes')),'Uncompressed '+NL)],unit="Bps")
total+=d.save()
d=Dash("05-channels","05 • Channels, clients & Pub/Sub","Channel status and connections, TLS observation, subscription and topic traffic.",["channel","top"])
d.row("Connectivity and messaging","Channel codes are displayed raw unless verified against the pinned exporter. Idle/inactive server-connection channels are not automatically failures. No certificate expiry metric was supplied.")
for title,name,unit,kind in [
("Channel status (raw)","ibmmq_channel_status","short","table"),("Simplified channel status (raw)","ibmmq_channel_status_squash","short","table"),
("Channel substate (raw)","ibmmq_channel_substate","short","table"),("Negotiated TLS protocol (raw)","ibmmq_channel_security_protocol","short","table"),
("Time since last channel message (reported)","ibmmq_channel_time_since_msg","short","table"),("Channel start time (epoch ms)","ibmmq_channel_start_epoch","dateTimeAsIso","table"),
("Current channel instances","ibmmq_channel_cur_inst","short","timeseries"),("Max instances","ibmmq_channel_attribute_max_inst","short","table"),("Max instances per client","ibmmq_channel_attribute_max_instc","short","table")]:
    d.add(title,live(ch(name)),kind=kind,unit=unit,legend=CL,desc="Filter a channel for large deployments. Time-since-message unit is not established by HELP.")
for title,name,counter in [
("Topic publishers","ibmmq_topic_publisher_count",False),("Topic subscribers","ibmmq_topic_subscriber_count",False),
("Subscription received rate","ibmmq_subscription_messsages_received",True),("Published to subscribers / s","ibmmq_qmgr_published_to_subscribers_message_count",True),
("Durable subscriptions created / s","ibmmq_qmgr_create_durable_subscription_count",True),("Non-durable subscriptions created / s","ibmmq_qmgr_create_non_durable_subscription_count",True),
("Subscription delete failures / s","ibmmq_qmgr_subscription_delete_failure_count",True),("Failed topic PUT rate","ibmmq_qmgr_failed_topic_mqput_mqput1_count",True)]:
    d.add(title,live(rate(name) if counter else m(name)),legend=LEG+' / {{topic}} / {{subscription}}',unit="ops" if counter else "short")
total+=d.save()
d=Dash("06-storage","06 • Logs, storage & MQ resources","Log pressure, filesystem health, memory, CPU and diagnostics.")
for title,name,unit,counter in [
("Primary log space utilization (reported %)","ibmmq_qmgr_log_current_primary_space_in_use_percentage","short",False),
("Primary log workload utilization (reported %)","ibmmq_qmgr_log_workload_primary_space_utilization_percentage","short",False),
("Log used bytes","ibmmq_qmgr_log_in_use_bytes","bytes",False),("Log maximum bytes","ibmmq_qmgr_log_max_bytes","bytes",False),
("Log filesystem free bytes","ibmmq_qmgr_log_file_system_free_space_bytes","bytes",False),("Log filesystem used bytes","ibmmq_qmgr_log_file_system_in_use_bytes","bytes",False),
("Logical writes / second","ibmmq_qmgr_log_logical_written_bytes","Bps",True),("Physical writes / second","ibmmq_qmgr_log_physical_written_bytes","Bps",True),
("Log write latency","ibmmq_qmgr_log_write_latency_seconds","s",False),("Log write size","ibmmq_qmgr_log_write_size_bytes","bytes",False),
("Log bytes required for media recovery","ibmmq_qmgr_log_required_for_media_recovery_bytes","bytes",False),
("Log reusable extents","ibmmq_qmgr_log_occupied_by_reusable_extents_bytes","bytes",False),
("QM filesystem free (reported %)","ibmmq_qmgr_queue_manager_file_system_free_space_percentage","short",False),
("QM filesystem used bytes","ibmmq_qmgr_queue_manager_file_system_in_use_bytes","bytes",False),
("MQ errors filesystem free (reported %)","ibmmq_qmgr_mq_errors_file_system_free_space_percentage","short",False),
("MQ trace filesystem free (reported %)","ibmmq_qmgr_mq_trace_file_system_free_space_percentage","short",False),
("FDC file count","ibmmq_qmgr_mq_fdc_file_count","short",False),
("MQ manager RAM estimate","ibmmq_qmgr_ram_total_estimate_for_queue_manager_bytes","bytes",False),
("Host RAM free (MQ reported %)","ibmmq_qmgr_ram_free_percentage","short",False),
("QM CPU user estimate (reported %)","ibmmq_qmgr_user_cpu_time_estimate_for_queue_manager_percentage","short",False),
("QM CPU system estimate (reported %)","ibmmq_qmgr_system_cpu_time_estimate_for_queue_manager_percentage","short",False),
("CPU load one minute (reported)","ibmmq_qmgr_cpu_load_one_minute_average_percentage","short",False)]:
    d.add(title,live(rate(name) if counter else m(name)),unit=unit)
total+=d.save()
d=Dash("07-infrastructure","07 • Hosts & monitoring pipeline","Node Exporter and local Prometheus health; actual host metrics require the installed node collector.")
host='job="node",'+N
def hm(name,extra=""):return m(name,host+extra)
d.add("Federation source reachability",rec('node_source_up',N),kind="table",mappings={0:("DOWN","red"),1:("UP","green")})
d.add("Local scrape health",m('up',N+',job=~"node|ibmmq-discovery|prometheus"'),kind="table",mappings={0:("DOWN","red"),1:("UP","green")})
d.add("CPU busy %",'100 * (1 - avg by(cluster,node) (rate('+hm('node_cpu_seconds_total',',mode="idle"')+'[$__rate_interval])))',unit="percent",legend=HL,minv=0,maxv=100)
d.add("Memory used %",'100 * (1 - '+hm('node_memory_MemAvailable_bytes')+' / '+hm('node_memory_MemTotal_bytes')+')',unit="percent",legend=HL,minv=0,maxv=100)
d.add("Memory available",hm('node_memory_MemAvailable_bytes'),unit="bytes",legend=HL)
d.add("Load averages",[(hm('node_load1'),'1m '+HL),(hm('node_load5'),'5m '+HL),(hm('node_load15'),'15m '+HL)])
fs=',fstype!~"tmpfs|devtmpfs|overlay|squashfs"'
d.add("Writable filesystem available %",'100 * '+hm('node_filesystem_avail_bytes',fs)+' / '+hm('node_filesystem_size_bytes',fs),unit="percent",legend=HL+' / {{mountpoint}}')
d.add("Filesystem available bytes",hm('node_filesystem_avail_bytes',fs),unit="bytes",legend=HL+' / {{mountpoint}}')
d.add("Disk read / write throughput",[('rate('+hm('node_disk_read_bytes_total')+'[$__rate_interval])','Read '+HL+' {{device}}'),('rate('+hm('node_disk_written_bytes_total')+'[$__rate_interval])','Write '+HL+' {{device}}')],unit="Bps")
d.add("Disk busy %",'100 * rate('+hm('node_disk_io_time_seconds_total')+'[$__rate_interval])',unit="percent",legend=HL+' / {{device}}')
d.add("Network traffic",[('rate('+hm('node_network_receive_bytes_total',',device!="lo"')+'[$__rate_interval])','RX '+HL+' {{device}}'),('rate('+hm('node_network_transmit_bytes_total',',device!="lo"')+'[$__rate_interval])','TX '+HL+' {{device}}')],unit="Bps")
d.add("Node uptime",'time() - '+hm('node_boot_time_seconds'),unit="s",legend=HL)
d.add("Discovery per-QM success",m('mq_http_sd_qmgr_collection_success','job="ibmmq-discovery",'+Q),kind="table",mappings={0:("FAILED","red"),1:("OK","green")})
d.add("Discovery refresh age",'time() - '+m('mq_http_sd_last_refresh_timestamp_seconds','job="ibmmq-discovery",'+N),unit="s",legend=HL)
d.add("Local Prometheus TSDB head series",m('prometheus_tsdb_head_series','job="prometheus",'+N),legend=HL)
d.add("Scrape duration",m('scrape_duration_seconds',N+',job=~"ibmmq|node|ibmmq-discovery|prometheus"'),unit="s",legend=HL+' / {{job}} / {{qmgr}}')
d.add("Scrape samples",m('scrape_samples_scraped',N+',job=~"ibmmq|node|ibmmq-discovery|prometheus"'),legend=HL+' / {{job}} / {{qmgr}}')
d.add("MQ exporter resident memory",live(m('process_resident_memory_bytes')),unit="bytes")
d.add("MQ exporter CPU cores",live(rate('process_cpu_seconds_total')),unit="short")
d.add("MQ exporter file descriptor use %",'100 * '+m('process_open_fds')+' / '+m('process_max_fds'),unit="percent")
d.add("Exporter collection time (raw)",live(m('ibmmq_qmgr_exporter_collection_time')))
d.add("Exporter publications (raw)",live(m('ibmmq_qmgr_exporter_publications')))
d.add("QSTATUS metadata collection (optional)",m("mq_qstatus_collection_success","job=\"node\","+Q),kind="table",mappings={0:("FAILED","red"),1:("OK","green")})
total+=d.save()
d=Dash("08-metric-explorer","08 • Full metric explorer","Inspect any exposed MQ exporter metric family, with native labels and values. Raw units are shown.",["metric"])
d.row("Metric catalog","Choose a metric from the current datasource. This explorer covers all 249 supplied families and future emitted names, including Go/process diagnostics. Counter values shown here are raw; use the focused dashboards for rates.")
d.add("Selected metric — raw time series",m('${metric}',A),width=24,height=12,legend="__auto",desc="Choose a narrow QM or time range when exploring high-cardinality metrics.")
d.add("Selected metric — raw label/value table",m('${metric}',A),kind="table",width=24,height=12,desc="Raw exporter label sets; no assumed value mappings.")
total+=d.save()
print(f"Generated {len(list(BASE.glob('*.json')))} dashboards, {total} panels")
