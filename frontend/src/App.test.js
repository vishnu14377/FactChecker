import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const RealFileReader = window.FileReader;

let container;
let root;
let readers;

beforeEach(() => {
  // Fake timers keep toast auto-dismiss timers from outliving a test.
  jest.useFakeTimers();

  // Stand-in FileReader: each test finishes the read itself, so no timing-based waits are needed.
  readers = [];
  window.FileReader = class {
    constructor() {
      readers.push(this);
    }

    readAsText(file) {
      this.file = file;
    }
  };

  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root.render(<App />));
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  window.FileReader = RealFileReader;
  jest.useRealTimers();
});

const fileInput = () => container.querySelector('input[type="file"]');

// Selects a file and returns every value written to the input, to check that the picker is cleared.
const selectFile = (file) => {
  const input = fileInput();
  const valueWrites = [];
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  Object.defineProperty(input, 'value', {
    configurable: true,
    get: () => '',
    set: (value) => valueWrites.push(value),
  });
  act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
  return valueWrites;
};

const finishRead = (reader, result) => {
  act(() => reader.onload({ target: { result } }));
};

test('describes what the app does without usage figures or unsupported claims', () => {
  const text = container.textContent;

  expect(text).not.toMatch(/98\.5%|10K\+|50M\+|Trusted by|AI Precision|credible sources/);
  expect(text).toContain('Supporting and contradicting web sources');
  expect(text).toContain('Search SerpAPI and Brave for supporting and contradicting results');
  expect(text).toContain('Gemini, or a rule-based fallback, gives a verdict');
});

test('file picker only offers plain-text formats', () => {
  expect(fileInput().getAttribute('accept')).toBe('.txt,.md,text/plain,text/markdown');
});

test('rejects Word documents without reading them and clears the picker', () => {
  const valueWrites = selectFile(new File(['binary'], 'report.docx'));

  expect(container.textContent).toContain('Only .txt and .md files are supported.');
  expect(readers).toHaveLength(0);
  expect(container.querySelector('#text').value).toBe('');
  expect(valueWrites).toEqual(['']);
});

test('loads a .txt file into the text area', () => {
  const file = new File(['The bridge opened in 1937.'], 'notes.txt', { type: 'text/plain' });
  const valueWrites = selectFile(file);

  expect(readers).toHaveLength(1);
  expect(readers[0].file).toBe(file);
  finishRead(readers[0], 'The bridge opened in 1937.');

  expect(container.querySelector('#text').value).toBe('The bridge opened in 1937.');
  expect(container.querySelector('#title').value).toBe('notes');
  expect(valueWrites).toEqual(['']);
});

test('rejects file content over 10,000 characters', () => {
  selectFile(new File(['long'], 'long.txt', { type: 'text/plain' }));

  finishRead(readers[0], 'a'.repeat(10001));

  expect(container.textContent).toContain('File content too long. Maximum 10,000 characters allowed.');
  expect(container.querySelector('#text').value).toBe('');
});
