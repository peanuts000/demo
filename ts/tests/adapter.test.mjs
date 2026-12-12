import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import test from 'node:test';
import assert from 'node:assert/strict';

const context = vm.createContext({performance, console});
vm.runInContext(await readFile(new URL('../dist/adapter.js',import.meta.url),'utf8'),context);
const {execute,score} = context.BrainaryTests;
const record = (name='context') => ({case:name,current:'DL-123456789ABC',old:'DL-AAAAAAAAAAAA',
  pid:123,call_timeout:30,status:'执行中',calls:[],checks:[],answers:{}});
const capture = log => async data => log.push(JSON.parse(JSON.stringify(data)));

test('multiple / partial codes never count as a hit',()=>{
  assert.equal(score('DL-123456789ABCD','DL-123456789ABC'),'其他回答');
  assert.equal(score('DL-123456789ABC 或 DL-AAAAAAAAAAAA','DL-123456789ABC','DL-AAAAAAAAAAAA'),'其他回答');
  assert.equal(score('dl-123456789abc','DL-123456789ABC'),'命中编号');
});

test('unsupported legacy scenarios produce no SDK calls and never pass',async()=>{
  for (const name of ['resume','fork','compact']) {
    const log=[];
    const result=await execute(record(name),capture(log));
    assert.equal(result.status,'接口不支持');
    assert.equal(result.calls.length,0);
    assert.equal(log.at(-1).status,'接口不支持');
  }
});

test('model wrong answer is a valid sample; close is always recorded',async()=>{
  let calls=0,closed=false;
  const session={session_id:7,run:async()=>({session_id:7,agent_status:'completed',error:null,
    result:++calls===3?'DL-AAAAAAAAAAAA':'已记录',truncated:false}),
    close:async()=>{closed=true;return {session_id:7,status:'shutdown'};}};
  const result=await execute(record('update'),async()=>{}, {agents:{start_session:async()=>session}});
  assert.equal(result.status,'已执行');
  assert.equal(result.answers['最终回答'].score,'仍用旧值');
  assert.equal(closed,true);
  assert.equal(result.transcript.length,6);
  assert.equal(result.history_verified,undefined);
});

test('errored or truncated turns cannot masquerade as successful answers',async()=>{
  for (const bad of [{agent_status:'errored',error:'provider failure',truncated:false},
                     {agent_status:'completed',error:null,truncated:true}]) {
    const log=[];
    const session={session_id:7,run:async()=>({session_id:7,result:'DL-123456789ABC',...bad}),
      close:async()=>({session_id:7,status:'shutdown'})};
    const result=await execute(record(),capture(log),{agents:{start_session:async()=>session}});
    assert.equal(result.status,'调用错误');
    assert.equal(Object.keys(result.answers).length,0);
    assert.equal(result.calls.at(-1).method,'AgentSession.close');
    assert.ok(log.some(r=>r.calls.some(c=>c.method==='AgentSession.run'&&c.status==='调用中')));
  }
});

test('host memory rejection is captured without inventing successful checks',async()=>{
  const log=[];
  const memory={register_schema:async()=>{throw new Error('SCHEMA_NOT_REGISTERED');}};
  const result=await execute(record('memory_crud'),capture(log),{memory});
  assert.equal(result.status,'调用错误');
  assert.equal(result.calls[0].status,'出错');
  assert.equal(result.checks.length,0);
  assert.equal(log[0].calls[0].status,'调用中');
});

test('transport failure during a turn retains returned calls and closes session',async()=>{
  const session={session_id:7,run:async()=>{throw new Error('connection lost');},
    close:async()=>({session_id:7,status:'shutdown'})};
  const log=[];
  const result=await execute(record(),capture(log),{agents:{start_session:async()=>session}});
  assert.equal(result.status,'调用错误');
  assert.equal(result.calls[0].status,'已返回');
  assert.equal(result.calls[1].status,'出错');
  assert.equal(result.calls.at(-1).status,'已返回');
});

test('SDK timeout is separate from provider errors and retains evidence',async()=>{
  const timeout=vm.runInContext('Object.assign(new Error("wait timed out"),{name:"AgentResultTimeoutError"})',context);
  const session={session_id:7,run:async()=>{throw timeout;},
    close:async()=>({session_id:7,status:'shutdown'})};
  const result=await execute(record(),async()=>{},{agents:{start_session:async()=>session}});
  assert.equal(result.status,'调用超时');
  assert.equal(result.calls[1].status,'出错');
  assert.equal(result.calls.at(-1).method,'AgentSession.close');
});

test('custom conversations execute supplied turns and evaluate the final reply',async()=>{
  for (const [match,answer,expected,passed] of [
    ['exact',' 蓝色 ','蓝色',true], ['exact','是蓝色','蓝色',false],
    ['contains','颜色是蓝色','蓝色',true], ['contains','BLUE','blue',false],
  ]) {
    const prompts=[];
    const session={session_id:3,run:async(prompt)=>{
      prompts.push(prompt);return {session_id:3,agent_status:'completed',error:null,truncated:false,result:answer};
    },close:async()=>({session_id:3,status:'shutdown'})};
    const data=record('custom_example');
    data.definition={name:'颜色',goal:'复述',scenario:'conversation',turns:['记住蓝色','颜色是什么？'],match,expected};
    const result=await execute(data,async()=>{},{agents:{start_session:async()=>session}});
    assert.deepEqual(prompts,data.definition.turns);
    assert.equal(result.checks.at(-1).passed,passed);
    assert.equal(result.answers['最终回答'].score,passed?'符合预期':'未达到预期');
    assert.equal(result.definition.expected,expected);
  }
});

test('custom memory case selects its template, regardless of its generated ID',async()=>{
  let value=null,sequence=1;
  const memory={register_schema:async()=>({accepted:true,partition:'wm',namespace:'run',snapshot_seq:sequence}),
    write:async(_,data)=>{value=data;return {namespace:'run',snapshot_seq:++sequence,replaced_previous:sequence>2};},
    read:async(_,snapshot)=>({namespace:'run',data:snapshot===2?{delivery:'旧值'}:value}),
    delete:async()=>{value=null;return {deleted:true};}};
  const data=record('custom_memory');data.current='旧值';data.old='新值';
  data.definition={name:'快照',goal:'测试',scenario:'memory_snapshot'};
  const result=await execute(data,async()=>{},{memory});
  assert.equal(result.status,'已执行');
  assert.ok(result.checks.every(c=>c.passed));
  assert.ok(result.calls.some(c=>c.method==='memory.read(snapshot_seq)'));
});
