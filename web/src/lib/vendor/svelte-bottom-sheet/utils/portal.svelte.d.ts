import { type Attachment } from 'svelte/attachments';
export declare const PORTAL_KEY: symbol;
/**
 * Returns a props object containing the attachment to portal the element to the body.
 */
export declare const withPortal: () => {
    [PORTAL_KEY]: Attachment<Element>;
};
