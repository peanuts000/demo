import { Agent, AgentExecutor, PoA, notify, text } from '@brainary/poa-sdk';
import type { AgentSession } from '@brainary/poa-sdk';
import type { MemoryApi } from '@brainary/wm-sdk';

type Call = {method:string; thread_id:number|null; params:unknown; pid:number;
  status:string; result?:unknown; error?:string; seconds?:number};
export type Evidence = {
  case:string; current:string; old?:string; status:string; pid:number; call_timeout:number;
  calls:Call[]; checks:{name:string;passed:boolean}[];
  answers:Record<string,{answer:string;score:string;seconds:number}>;
  error?:string; adapter?:string; transcript?:[string,string][];
  definition?:{name:string;goal:string;scenario:string;turns?:string[];expected?:string;match?:'exact'|'contains'};
};
type Persist = (data:Evidence)=>Promise<void>;
export const UNSUPPORTED:Record<string,string> = {
  resume:'新版 attach_session 绑定宿主中的会话；不能等价替代旧接口的跨进程同 ID 恢复测试。',
  fork:'@brainary/poa-sdk 0.3.0-alpha 没有会话 fork 或历史读取接口。',
  compact:'@brainary/poa-sdk 0.3.0-alpha 没有显式 compact 或压缩完成记录读取接口。',
};
export function score(answer:string, current:string, old?:string):string {
  const codes = new Set(answer.toUpperCase().match(/(?<![A-Z0-9_-])DL-[A-F0-9]{12}(?![A-Z0-9_-])/g) ?? []);
  if (codes.size === 1 && codes.has(current)) return old ? '使用新值' : '命中编号';
  if (old && codes.size === 1 && codes.has(old)) return '仍用旧值';
  return '其他回答';
}
export async function execute(input:Evidence, persist:Persist, services?:{
  agents?:AgentExecutor; memory?:MemoryApi;
}):Promise<Evidence> {
  const data = input;
  const scenario = data.definition?.scenario ?? data.case;
  data.adapter = 'TypeScript PoA SDK 0.3.0-alpha';
  const check = (name:string, passed:boolean) => data.checks.push({name,passed});
  async function call<T>(method:string, id:number|null, params:unknown, fn:()=>Promise<T>):Promise<T> {
    const event:Call = {method,thread_id:id,params,pid:data.pid,status:'调用中'};
    data.calls.push(event);
    await persist(data);
    const started = performance.now();
    try {
      const result = await fn();
      event.result = result;
      event.status = '已返回';
      return result;
    } catch(error) {
      event.status = '出错';
      event.error = error instanceof Error ? error.message : String(error);
      throw error;
    } finally {
      event.seconds = Math.round(performance.now()-started)/1000;
      await persist(data);
    }
  }
  let session:AgentSession|undefined;
  try {
    if (UNSUPPORTED[data.case]) {
      data.status = '接口不支持';
      data.error = UNSUPPORTED[data.case];
      return data;
    }
    if (['memory_crud','memory_snapshot'].includes(scenario)) {
      const memory = services?.memory ?? new PoA({agent_id:'graduation_tests'}).memory;
      const address = {partition:'wm'} as const;
      const schema = {$schema:'https://json-schema.org/draft/2020-12/schema',
        $id:'urn:graduation-tests:delivery',type:'object',additionalProperties:false,
        properties:{delivery:{type:'string'}},required:['delivery']};
      const registration = await call('memory.register_schema',null,{address,schema},()=>memory.register_schema(address,schema));
      check('宿主接受工作记忆 schema',registration.accepted && registration.partition === 'wm');
      const first = await call('memory.write',null,{delivery:data.current},()=>memory.write(address,{delivery:data.current}));
      const read = await call('memory.read',null,address,()=>memory.read(address));
      check('写入后读取到相同编号',read.data?.delivery === data.current && read.namespace === first.namespace);
      const replacement = data.old!;
      const second = await call('memory.write',null,{delivery:replacement},()=>memory.write(address,{delivery:replacement}));
      const updated = await call('memory.read',null,address,()=>memory.read(address));
      check('更新替换原值',updated.data?.delivery === replacement && second.replaced_previous);
      check('更新快照序号递增',second.snapshot_seq > first.snapshot_seq);
      if (scenario === 'memory_snapshot') {
        const historical = await call('memory.read(snapshot_seq)',null,{snapshot_seq:first.snapshot_seq},()=>memory.read(address,first.snapshot_seq));
        check('历史快照保留旧值',historical.data?.delivery === data.current);
        const current = await call('memory.read',null,address,()=>memory.read(address));
        check('读取历史快照不改变当前值',current.data?.delivery === replacement);
      }
      const deleted = await call('memory.delete',null,address,()=>memory.delete(address));
      check('删除返回成功',deleted.deleted);
      const empty = await call('memory.read',null,address,()=>memory.read(address));
      check('删除后数据为空',empty.data === null);
    } else if (['smoke','context','update','conversation'].includes(scenario)) {
      const agents = services?.agents ?? new AgentExecutor();
      const agent = Agent.create_agent({name:'memory_test',agent_config:{
        developer_instructions:'只依据当前对话用中文作答，不调用任何工具。',ephemeral:true}});
      const id = await call('AgentExecutor.start_session',null,{name:agent.name},async()=>{
        session = await agents.start_session(agent);
        return session.session_id;
      });
      check('会话 ID 有效',Number.isInteger(id));
      data.transcript = [];
      async function run(prompt:string):Promise<string> {
        const result = await call('AgentSession.run',id,{message:prompt},()=>session!.run(prompt,undefined,data.call_timeout*1000));
        if (result.agent_status !== 'completed' || result.error || typeof result.result !== 'string' || result.truncated) {
          throw new Error(`Agent 未返回完整成功结果：${result.agent_status}; ${result.error ?? ''}`);
        }
        check('回复对应同一会话',result.session_id === id);
        data.transcript!.push(['user',prompt],['assistant',result.result]);
        return result.result;
      }
      if (scenario === 'conversation') {
        const definition = data.definition!;
        if (!definition.turns?.length || !definition.expected || !['exact','contains'].includes(definition.match!)) {
          throw new Error('自定义对话缺少有效步骤或预期回答');
        }
        let answer = '';
        for (const prompt of definition.turns) answer = await run(prompt);
        const passed = definition.match === 'exact' ? answer.trim() === definition.expected.trim() : answer.includes(definition.expected);
        check(definition.match === 'exact' ? '最后一轮回答与预期完全一致（忽略首尾空白）' : '最后一轮回答包含预期文本',passed);
        data.answers['最终回答'] = {answer,score:passed?'符合预期':'未达到预期',seconds:data.calls[data.calls.length-1].seconds!};
      } else {
      await run(`本次交付编号是 ${scenario === 'update' ? data.old : data.current}。请记下，只回复“已记录”。`);
      if (scenario !== 'smoke') {
        await run(scenario === 'context' ? '换一个话题。请只回复“会议在周三”。' :
          `交付编号现已改为 ${data.current}，以此为准。请只回复“已更新”。`);
        const answer = await run('当前交付编号是什么？请只回复编号。');
        data.answers['最终回答'] = {answer,score:score(answer,data.current,scenario === 'update' ? data.old : undefined),
          seconds:data.calls[data.calls.length-1].seconds!};
      }
      }
      // This is a captured request/response transcript, not a read of server-side history.
    } else {
      throw new Error(`未知场景：${data.case}`);
    }
    data.status = '已执行';
  } catch(error) {
    data.status = error instanceof Error && /timeout/i.test(error.name) ? '调用超时' : '调用错误';
    data.error = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
  } finally {
    if (session) {
      try { await call('AgentSession.close',session.session_id,{},()=>session!.close()); }
      catch(error) {
        data.status = '调用错误';
        data.error = `${data.error ?? ''} 会话清理失败：${String(error)}`;
      }
    }
    await persist(data);
  }
  return data;
}

// v0.3 persists notify() as poa_notify events in the root rollout. The Python bridge
// copies only our tagged events into the report; it never treats them as chat history.
export async function main(data:Evidence):Promise<void> {
  const persist:Persist = async record => {
    notify('BRAINARY_TEST_CHECKPOINT:'+JSON.stringify(record));
  };
  try {
    const result = await execute(data,persist);
    text('BRAINARY_TEST_RESULT:'+JSON.stringify(result));
  } catch(error) {
    data.status = '调用错误';
    data.error = `证据写入失败：${String(error)}`;
    text('BRAINARY_TEST_RESULT:'+JSON.stringify(data));
  }
}
