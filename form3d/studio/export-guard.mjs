// Called after probing the staged streams and immediately before publication.
export async function checkExportSources(job, ensureCurrent, find) {
  const {comparison,inputs,version} = job.sources;
  const checks = [ensureCurrent()];
  if (comparison?.other) checks.push(ensureCurrent(comparison.other,comparison.root));
  await Promise.all(checks);
  if (job.cancelled) throw Error('导出已停止');
  if (inputs) {
    const current = find(job.id);
    if (JSON.stringify([inputs,version]) !== JSON.stringify([current.inputs,current.perf.directionVersion]))
      throw Error('导出期间表演或编排已改变，请重新载入后再导出');
  }
}
