export const handleEscapeKey = (callback) => {
    const onKeyDown = (event) => {
        if (event.key !== 'Escape' || event.defaultPrevented)
            return;
        callback(event);
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
        document.removeEventListener('keydown', onKeyDown);
    };
};
