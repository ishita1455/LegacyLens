/**
 * Verification script for cleanFilePath helper function
 * Run with: node verify-cleanfilepath.js
 */

// Helper function from CodeExplorer.jsx
const cleanFilePath = (filePath) => {
  if (!filePath) return filePath;
  return filePath.replace(/^\/projects\/[^\/]+\//, '');
};

// Test cases
const tests = [
  {
    name: 'Remove /projects/{repoName}/ prefix',
    input: '/projects/SketchFill/src/main.py',
    expected: 'src/main.py'
  },
  {
    name: 'Handle nested directories',
    input: '/projects/SketchFill/src/utils/helper.py',
    expected: 'src/utils/helper.py'
  },
  {
    name: 'Handle different repository names',
    input: '/projects/AnotherRepo/lib/index.js',
    expected: 'lib/index.js'
  },
  {
    name: 'Return unchanged if no prefix',
    input: 'src/main.py',
    expected: 'src/main.py'
  },
  {
    name: 'Handle root-level files',
    input: '/projects/SketchFill/README.md',
    expected: 'README.md'
  },
  {
    name: 'Handle null',
    input: null,
    expected: null
  },
  {
    name: 'Handle undefined',
    input: undefined,
    expected: undefined
  },
  {
    name: 'Handle empty string',
    input: '',
    expected: ''
  }
];

console.log('Running cleanFilePath verification tests...\n');

let passed = 0;
let failed = 0;

tests.forEach(test => {
  const result = cleanFilePath(test.input);
  const isPass = result === test.expected;
  
  if (isPass) {
    passed++;
    console.log(`✓ ${test.name}`);
    console.log(`  Input: ${JSON.stringify(test.input)}`);
    console.log(`  Output: ${JSON.stringify(result)}`);
  } else {
    failed++;
    console.log(`✗ ${test.name}`);
    console.log(`  Input: ${JSON.stringify(test.input)}`);
    console.log(`  Expected: ${JSON.stringify(test.expected)}`);
    console.log(`  Got: ${JSON.stringify(result)}`);
  }
  console.log('');
});

console.log('='.repeat(50));
console.log(`Results: ${passed} passed, ${failed} failed`);

if (failed === 0) {
  console.log('✓ All tests passed!');
  process.exit(0);
} else {
  console.log('✗ Some tests failed');
  process.exit(1);
}
