import { createContext } from 'svelte';
export const [getSheetContext, setSheetContext] = createContext();
const openSheetStack = [];
export const registerOpenSheet = (id) => {
    const existingIndex = openSheetStack.indexOf(id);
    if (existingIndex !== -1) {
        openSheetStack.splice(existingIndex, 1);
    }
    openSheetStack.push(id);
};
export const unregisterOpenSheet = (id) => {
    const existingIndex = openSheetStack.indexOf(id);
    if (existingIndex !== -1) {
        openSheetStack.splice(existingIndex, 1);
    }
};
export const isTopSheet = (id) => {
    return openSheetStack[openSheetStack.length - 1] === id;
};
