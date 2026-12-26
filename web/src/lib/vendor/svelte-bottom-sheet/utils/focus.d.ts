export declare const FOCUSABLE_SELECTOR = "button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex=\"-1\"])";
export declare const focusUtils: {
    /**
     * Get all focusable elements within a container
     */
    getElements(container: HTMLElement | Document, selector?: string): HTMLElement[];
    /**
     * Trap focus within a container.
     * Works even if the container has no focusable children.
     */
    trap(container: HTMLElement, options?: {
        selector?: string;
        autoFocus?: boolean;
        restoreFocus?: boolean;
    }): Promise<() => void>;
    /**
     * Automatically focus the first or last focusable element in a container
     */
    auto(containerOrSelector: HTMLElement | string, options?: {
        selector?: string;
        select?: "first" | "last";
    }): void;
    /**
     * Logic to move focus
     */
    shift(params: {
        current: HTMLElement;
        dir: 1 | -1 | "home" | "end";
        container: HTMLElement;
        selector?: string;
        loop?: boolean;
        onShift?: (next: HTMLElement, prev: HTMLElement) => void;
    }): void;
    /**
     * Use this in your onkeydown handlers.
     */
    handleRoving(e: KeyboardEvent, options: {
        root: string;
        item: string;
        loop?: boolean;
        onShift?: (next: HTMLElement, prev: HTMLElement) => void;
    }): void;
};
