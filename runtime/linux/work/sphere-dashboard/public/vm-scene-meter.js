if (window.self === window.top && location.pathname === '/vm-visualizer/04/' && !new URLSearchParams(location.search).has('scene')) {
 location.replace('/?interact=ubuntu-04');
}
// Passive measurement only: leave Viser/Three's animation scheduling untouched.
// Count browser frames that actually issue WebGL draws, separate from source pose updates.
(()=>{const native=requestAnimationFrame.bind(window);let drew=false,frames=0,drawCalls=0,at=performance.now();
for(const C of [window.WebGLRenderingContext,window.WebGL2RenderingContext])if(C)for(const key of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){const original=C.prototype[key];if(original)C.prototype[key]=function(...args){drew=true;drawCalls++;return original.apply(this,args);};}
function meter(now){if(drew){frames++;drew=false;}if(now-at>=3000){const fps=frames*1000/(now-at);document.documentElement.dataset.renderFps=fps.toFixed(2);parent.postMessage({type:'vm-scene-fps',fps},location.origin);fetch('/api/vm-scene-metrics',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({vm:'04',revision:'viser-1.0.30-performance-v2',frames,seconds:(now-at)/1000,draw_calls:drawCalls,dpr:window.devicePixelRatio||1})}).catch(()=>{});frames=0;drawCalls=0;at=now;}native(meter);}native(meter);
})();
