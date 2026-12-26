import { createAttachmentKey } from 'svelte/attachments';
export const INTERNAL_REF_KEY = createAttachmentKey();
/**
 * Returns a props object containing the attachment for a ref.
 */
export const withRef = (setter) => {
    return {
        [INTERNAL_REF_KEY]: ((node) => {
            setter(node);
            return () => setter(null);
        })
    };
};
