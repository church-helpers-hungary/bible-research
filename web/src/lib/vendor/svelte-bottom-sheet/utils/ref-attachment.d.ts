import { type Attachment } from 'svelte/attachments';
export declare const INTERNAL_REF_KEY: symbol;
/**
 * Returns a props object containing the attachment for a ref.
 */
export declare const withRef: (setter: (el: HTMLElement | null) => void) => {
    [INTERNAL_REF_KEY]: Attachment<Element>;
};
