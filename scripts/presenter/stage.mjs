/** Supply evaluated poses and the transparent take's camera to the selected stage. */
import {Presenter} from '/presenter.mjs'
async function post(path, body) {
    const res = await fetch('/worker/'+path, {method:'POST',body})
    if (!res.ok) throw Error('帧写入失败 '+path)
}
async function render() {
    const clock = performance.now()
    const {profile, size:[width,height], samples, rig} = await (await fetch('/worker/request')).json()
    const {camera, webgl} = profile
    const canvas = document.querySelector('canvas')
    const stage = await Presenter.open(canvas, width * webgl.scale, height * webgl.scale,
        undefined, webgl.form3d ? {defaultStyle:webgl.style} : undefined)
    const {camera:c, actor} = stage
    if (actor.data.look.id !== (webgl.form3d ? rig : webgl.identity)) throw Error('工程指定的形象与演播室不一致')
    if (!webgl.form3d && webgl.fit) {
        const {seatCapeFacing} = await import('/'+webgl.fit)
        if (!seatCapeFacing(actor.parts)) throw Error('披肩结构有变化，请复核滚边及模型版本')
    }
    const out = document.createElement('canvas')
    out.width = width; out.height = height
    const ctx = out.getContext('2d', {alpha:true})
    ctx.imageSmoothingQuality = 'high'
    ctx.globalCompositeOperation = 'copy'
    const {distance,center} = camera
    c.top = camera.height * .5; c.bottom = -c.top
    c.right = c.top * width/height; c.left = -c.right
    c.position.set(0,center,distance); c.lookAt(0,center,0)
    c.updateProjectionMatrix(); c.updateMatrixWorld(true)
    const motion = actor.catalog.find(x => x.code === webgl.action)
    if (!motion) throw Error('缺少动作 ' + webgl.action)
    const base = Object.fromEntries(actor.data.faceControls.map(name => [name,0]))
    const times = [], begin = performance.now()
    for (const [index, v, seconds, write, first] of samples) {
        const before = performance.now()
        const face = {...base}
        for (const [name,[key,gain,bias]] of Object.entries(profile.face)) {
            face[name] = (v[key]??0) * gain + bias
        }
        const f = {
            frame:index+1, seconds, code:motion.code, body:0, face, variation:0,
            contact:0, viewYaw:0, view:'host', shot:{view:'host',at:1},
            pose:{nod:v.nod??0,turn:v.yaw??0,tilt:v.tilt??0,lean:v.breath??0,
                  twist:0,roll:0,relax:0,reach:0,wrist:0}
        }
        if (webgl.form3d) {
            await stage.drawPose(f,{reset:first, simulationOnly:!write, style:webgl.style, look:webgl})
            if (!write) {
                if (index % 120 === 0) await post('progress','')
                continue
            }
        } else {
            stage.seekPose(f,0)
            stage.ground.frame(f)
            stage.fusion.frame(f,c)
            stage.renderer.render(stage.scene,c)
            if (stage.gl.isContextLost()) throw Error('WebGL 上下文丢失')
        }
        ctx.drawImage(canvas,0,0,width,height)
        const blob = await new Promise(ok => out.toBlob(ok,'image/png'))
        if (!blob) throw Error('无法导出 PNG')
        await post('image/'+index,blob)
        times.push((performance.now()-before)/1000)
    }
    const stats = {gpu:stage.gpu, load:(begin-clock)/1000, seconds:times}
    stage.dispose()
    await post('done',JSON.stringify(stats))
}
render().catch(e => post('fail',String(e.stack||e)))
