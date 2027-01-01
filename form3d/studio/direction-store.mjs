import {statSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

// Keep exact timestamps as strings, matching the writer's file_version().
export function fileVersion(path) {
  const info=statSync(path,{bigint:true,throwIfNoEntry:false});
  return info?String(info.size)+':'+String(info.mtimeNs):'-'
}

const writer=fileURLToPath(new URL('./publication.py',import.meta.url));
export function commitDirection(env, {notes,inputs}, expected, plan) {
  const data={path:notes,inputs,expected,plan};
  try{
    return JSON.parse(execFileSync(env.FORM3D_PYTHON,['-X','utf8','-B',writer],
      {input:JSON.stringify(data),env,windowsHide:true,encoding:'utf8',stdio:'pipe'}))
  }catch(error){throw Error(error.stderr?.trim()||error.message)}
}
