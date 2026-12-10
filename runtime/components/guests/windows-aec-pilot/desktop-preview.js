// Each visible preview reads the newest shared guest snapshot once per ten seconds.
function startDesktopPreview(image, endpoint, onState) {
    const lifetime = new AbortController();
    let pending = false;
    let displayed;
    async function refresh() {
        if (document.hidden || pending || lifetime.signal.aborted) return;
        pending = true;
        let next;
        try {
            const response = await fetch(endpoint, {
                cache: 'no-store',
                signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(6000)])
            });
            if (!response.ok) throw new Error('Guest preview unavailable');
            next = URL.createObjectURL(await response.blob());
            const test = new Image();
            test.src = next;
            await test.decode();
            if (lifetime.signal.aborted) return;
            image.src = next;
            image.hidden = false;
            if (displayed) URL.revokeObjectURL(displayed);
            displayed = next;
            next = null;
            onState(true);
        } catch {
            if (!lifetime.signal.aborted) {
                image.hidden = !displayed;
                onState(false, Boolean(displayed));
            }
        } finally {
            if (next) URL.revokeObjectURL(next);
            pending = false;
        }
    }
    refresh();
    const timer = setInterval(refresh, 10000);
    return () => {
        lifetime.abort();
        clearInterval(timer);
        image.hidden = true;
        image.removeAttribute('src');
        if (displayed) URL.revokeObjectURL(displayed);
    };
}
