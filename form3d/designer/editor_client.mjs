// Capture revision and session at request time, including replacement of an open project.
export function createClient(session, send = fetch) {
  let latestSession = '';
  return async function request(path, data) {
    const options = data
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session: session.base?.session || latestSession,
            if_rev: session.base?.rev,
            ...(['new','open','save'].includes(path) ? {if_axes_rev:session.base?.axes_rev ?? 0} : {}),
            ...data,
          }),
        }
      : {};
    const response = await send('/api/' + path, options);
    if (response.ok && path === 'export') return response.blob();
    const result = await response.json();
    if (!response.ok) {
      latestSession = result.session;
      throw Object.assign(new Error(result.error), { code: result.code });
    }
    return result;
  };
}
