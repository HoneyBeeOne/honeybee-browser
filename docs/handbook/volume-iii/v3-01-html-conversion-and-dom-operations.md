# V3-01 — HTML Conversion and DOM Operations

## 1. Introduction

A browser needs an internal representation of a document before it can perform operations such as finding elements, calculating styles, laying out content, and painting a page.

HoneyBee uses Lexbor to parse HTML, then converts the parsed result into its own Document Object Model (DOM). The resulting tree is owned by HoneyBee and is independent of the lifetime of the Lexbor document used during parsing.

This chapter explains:

- Where HTML parsing and conversion fit into the rendering pipeline.
- How `html::parse()` produces a HoneyBee DOM.
- How the DOM represents documents, elements, and text.
- How ownership and parent-child relationships work.
- How code can navigate and read the resulting tree.
- How the HTML preview component consumes the DOM.
- What the current implementation and tests establish—and what they do not.

The focus is the implementation in HoneyBee, not a general description of every feature of the HTML or DOM standards.

## 2. From HTML source to HoneyBee DOM

HoneyBee's HTML conversion code is located in:

- `src/renderer/html/convert.cpp`
- `src/renderer/html/convert.hpp`

The public parsing entry point is:

```cpp
std::unique_ptr<dom::Document> parse(std::string_view html);
```

The function accepts an HTML string view and returns a pointer to a HoneyBee `dom::Document`, managed through `std::unique_ptr`.

A successful result is a HoneyBee-owned tree. The caller does not need to retain the Lexbor document that was used to parse the source.

The converter's interface documentation describes the failure behavior:

- It returns `nullptr` if Lexbor cannot allocate or parse the document.
- Malformed HTML is handled by Lexbor's parser and normalization behavior.
- The returned DOM is fully owned by HoneyBee.
- The Lexbor document is destroyed before `parse()` returns.

The converter is also deliberately isolated: `convert.cpp` is the project's Lexbor-facing implementation file outside the vendored `third_party` code. This boundary helps keep Lexbor-specific types and operations out of the rest of the renderer.

## 3. The conversion process

At a high level, conversion follows these steps:

1. Create a Lexbor HTML document.
2. Check whether document allocation succeeded.
3. Parse the supplied HTML.
4. If parsing fails, destroy the Lexbor document and return a null result.
5. Create a HoneyBee `dom::Document`.
6. Obtain the root of the parsed Lexbor document.
7. Recursively convert its children into HoneyBee nodes.
8. Destroy the Lexbor document.
9. Return the HoneyBee document.

The conversion code handles element and text nodes:

- For an element, it copies the element's local name and attributes into HoneyBee-owned strings and containers, then recursively converts its children.
- For a text node, it copies the text into a HoneyBee `TextNode`.

The converter skips comments, doctypes, and processing instructions. They are not represented as nodes in the current HoneyBee DOM model.

The conversion of strings is also defensive: the Lexbor string-reading helper returns an empty string when given a null pointer or a zero-length value.

### 3.1 What the conversion preserves

The converter copies the information represented by HoneyBee's current DOM classes:

- Element local names.
- Attribute qualified names and values.
- Text-node content.
- Parent-child hierarchy for the converted nodes.

This is not a lossless copy of the parsed Lexbor tree. Comments, doctypes, and processing instructions are omitted. The current `Element` representation also does not store namespace URIs or other namespace-related metadata.

For example, using an element's local name does not by itself preserve all the information needed to distinguish elements from different namespaces. This is a relevant limitation when considering markup such as SVG or MathML.

The resulting DOM should therefore be understood as HoneyBee's current internal representation, not as a complete preservation of every aspect of the parsed HTML document.

### Why copy the parsed data?

The key architectural decision is that HoneyBee does not retain Lexbor node objects as its DOM representation.

Instead, it copies the information it needs into its own node classes. This gives the renderer a project-owned data structure and avoids requiring the Lexbor document to remain alive after conversion.

This is an ownership and architecture choice. It should not be confused with a claim that HoneyBee currently implements every DOM interface or behavior defined by web standards.

## 4. The HoneyBee DOM model

The DOM implementation is located in:

- `src/renderer/dom/node.hpp`
- `src/renderer/dom/node.cpp`

The current node model has three node types:

| Node type | Purpose |
|---|---|
| `Document` | Represents the document tree's root. |
| `Element` | Represents an HTML element, including its tag name and attributes. |
| `TextNode` | Represents a text node containing string data. |

The common `Node` base class provides the shared tree structure and operations.

### 4.1 Document and element data

An `Element` stores:

- Its tag name as a string.
- Its attributes in an `std::unordered_map<std::string, std::string>`.
- Its children through the common node structure.

An attribute can be set or retrieved through the element's attribute operations. Setting an attribute with an existing name replaces its previous value.

One important API detail is that retrieving a missing attribute returns an empty string. As a result, the current getter does not distinguish between an absent attribute and an attribute whose value is empty.

A `TextNode` stores its text as a string.

The current model is intentionally smaller than a complete standards-compliant DOM. Its three node types provide the structures needed by the current implementation; they should not be interpreted as evidence that all standard node categories and APIs are supported.

### 4.2 Ownership and parent-child relationships

HoneyBee uses C++ smart pointers to represent ownership.

Each node stores its children in:

```cpp
std::vector<std::unique_ptr<Node>>
```

The parent pointer is a raw `Node*`. It is a non-owning back-pointer: it allows a child to refer to its parent without creating a second ownership relationship.

The `append_child()` operation:

1. Ignores a null child pointer.
2. Sets the child's parent pointer to the receiving node.
3. Moves the child into the parent's child vector.

This creates a clear ownership direction:

- A parent owns its children.
- A child does not own its parent.
- Destroying the owning tree releases its child nodes through `unique_ptr`.

The `Node` class also deletes copy and move construction and assignment. This prevents ordinary copying or moving of individual node objects from accidentally disrupting the tree's ownership and parent-pointer relationships.

#### Tree integrity is a caller responsibility

The ownership model assumes that the parent-child relationships form a valid, acyclic tree.

Although `append_child()` establishes the parent pointer and transfers ownership, it does not check whether the new child is already an ancestor of the receiving node. It does not independently prevent cycles or enforce every possible tree invariant.

Code constructing or modifying the DOM must therefore preserve a valid tree structure. The current implementation provides the ownership mechanism, but callers remain responsible for using it consistently.

### 4.3 Why this ownership model matters

A tree needs an unambiguous owner for each node. If both parent and child owned each other, the structure could create ownership cycles. If no object owned a node, its lifetime would become difficult to manage.

HoneyBee's design avoids these problems by making the parent responsible for child lifetime and keeping the reverse relationship non-owning.

The HTML converter's independent ownership model complements this design: the converted tree remains valid after the temporary Lexbor document is destroyed.

## 5. Reading and navigating the DOM

The current DOM implementation provides a small set of useful tree operations.

### 5.1 `text_content()`

`text_content()` returns the concatenation of descendant text-node data in document order.

The implementation traverses the child tree recursively and appends text-node data. It does not insert spaces or other separators between adjacent text nodes. For example, if two descendant text nodes contain `"Hello"` and `"world"`, the concatenated result is `"Helloworld"` unless the source text itself contains a separating space.

An important implementation detail is that the method operates on descendants. When invoked directly on a `TextNode`, it does not return that node's own stored data, because the method iterates over children rather than reading the receiving node's data.

This operation reads text from the DOM tree. It does not account for CSS visibility, layout, generated content, or whether text is visually displayed.

The implementation's documentation also makes clear that text content can include text from locations such as `<title>` and `<head>`. It is not restricted to visible body text.

### 5.2 `find_element()`

`find_element()` searches for an element with a specified tag name.

The search:

- Examines descendants rather than treating the receiving node itself as the match.
- Traverses children in order.
- Checks each child element before recursively searching that child's descendants.
- Returns the first matching descendant found.
- Compares tag names using exact, case-sensitive string equality.

This is a first-match, depth-first descendant search. It is not a CSS selector engine and does not provide selector matching, attribute queries, or a collection of all matching elements.

Both const and non-const forms are available.

HTML parsing normally supplies normalized element names through Lexbor. However, the DOM class itself does not normalize tag names when elements are manually constructed. Code constructing elements directly must therefore use the expected casing when relying on `find_element()`.

### 5.3 `Document::title()`

`Document::title()` uses `find_element("title")` to locate the first descendant `<title>` element.

It returns that element's text content. If no title element exists, it returns an empty string.

An empty `<title>` also produces an empty string.

This behavior is a convenience operation implemented on top of the DOM's existing traversal and text-reading functions.

## 6. HTML preview as a DOM consumer

The HTML preview implementation is located in:

`src/renderer/html/preview.cpp`

It demonstrates how a component can use the parser and DOM without depending directly on Lexbor.

The preview operation follows this general sequence:

1. Parse the supplied HTML.
2. If parsing returns null, produce a preview with the title `"Parse error"` and empty text.
3. Read the document title.
4. Find the first descendant `<body>` element.
5. Read the body's text content.
6. Truncate the text if it exceeds the configured maximum.
7. Return the title and preview text.

The truncation helper uses `std::string::size()` and `std::string::substr()`. If the text exceeds the maximum length, it truncates the string and appends `"..."`.

This means the current limit is based on string length in bytes, not Unicode characters or grapheme clusters. A multibyte UTF-8 character may therefore be split at a truncation boundary.

The preview is a useful example of separation between responsibilities:

- The converter handles HTML parsing and conversion.
- The DOM provides tree storage and traversal.
- The preview component consumes the DOM to produce a small piece of derived information.

The preview is not a full rendering operation. It does not calculate styles, perform layout, or determine which text is actually visible on screen.

## 7. Tests and verified behavior

The relevant tests are located in:

- `tests/test_convert.cpp`
- `tests/test_dom.cpp`
- `tests/test_preview.cpp`

The test executable was built successfully in the handbook workspace, and all three focused suites passed.

### 7.1 HTML converter tests

The converter suite contains eight test cases:

1. `parse extracts title`
2. `parse with missing title returns empty`
3. `parse handles malformed HTML`
4. `parse handles empty input`
5. `parse preserves UTF-8 content`
6. `parse preserves attributes`
7. `parse preserves element hierarchy`
8. `parse builds fully-owned tree (lexbor destroyed)`

**Result: 8 test cases, 31 assertions passed.**

These tests cover title extraction, empty and malformed input, a UTF-8 example, attribute and hierarchy preservation, and the independence of the converted tree from the Lexbor document's lifetime.

The ownership test is especially important because it exercises the architectural boundary between the parser's temporary document and the returned HoneyBee DOM.

### 7.2 DOM tests

The DOM suite contains nine test cases:

1. `Empty document has no title and no text`
2. `Element holds tag and attributes`
3. `Element overrides attribute value on re-set`
4. `append_child sets parent back-pointer`
5. `text_content concatenates descendant text nodes`
6. `title finds first <title> anywhere in tree`
7. `title returns empty when no <title> present`
8. `Empty <title> returns empty string`
9. `Deeply nested tree computes text_content`

**Result: 9 test cases, 21 assertions passed.**

These tests cover basic node data, attribute replacement, parent-pointer setup, recursive text extraction, title lookup, and nested tree behavior.

### 7.3 HTML preview tests

The preview suite contains seven test cases:

1. `make_preview extracts title and text`
2. `make_preview with no title leaves title empty`
3. `make_preview truncates text longer than max_text`
4. `make_preview honors custom max_text`
5. `make_preview handles malformed HTML`
6. `make_preview handles empty input`
7. `make_preview does not append ellipsis at or below max_text`

**Result: 7 test cases, 15 assertions passed.**

These tests cover title and body-text extraction, default and custom truncation limits, malformed and empty input, and the boundary condition where text does not exceed the configured limit.

### 7.4 Consolidated test result

The targeted local run produced the following results:

| Test suite | Test cases | Assertions | Result |
|---|---:|---:|---|
| HTML converter | 8 | 31 | Passed |
| DOM | 9 | 21 | Passed |
| HTML preview | 7 | 15 | Passed |
| **Total** | **24** | **67** | **All passed** |

The test executable was built and the focused suites were run on branch `feat/handbook-inventory-validation-3b3`, at commit `7acff19163222ae73da385e80f7303112e40dab4`.

The local `origin/main` reference at the time was `fba52daff981137a8bba1da690c7c400f7d1fe81`.

A subsequent source comparison confirmed that the relevant implementation files, test files, build configuration, and ADR-007 were identical between the tested commit and that `origin/main` revision. This supports applying the focused test results to the corresponding code at that recorded main revision, while preserving the distinction that the test command itself ran from the feature-branch checkout.

### 7.5 What the tests do not establish

The passing tests demonstrate the specific cases they exercise. They do not establish every possible behavior of the parser or DOM.

For example:

- The malformed-HTML tests do not establish complete HTML parsing conformance.
- The UTF-8 test demonstrates a particular UTF-8 example, not exhaustive encoding coverage.
- The DOM tests exercise the implemented tree operations, not every behavior in the DOM standard.
- The ownership test exercises the returned tree after Lexbor destruction, but does not test every possible invalid tree mutation.
- The tests do not establish namespace preservation for SVG, MathML, or other namespace-sensitive content.

These distinctions matter when documenting current capabilities and deciding what should be implemented next.

## 8. Current limitations and interpretation

The implementation and tests establish a useful foundation, but their scope should be described accurately.

### 8.1 DOM scope

The current DOM model supports document, element, and text nodes. The converter skips comments, doctypes, and processing instructions.

The implementation should not be described as a complete implementation of the browser DOM standard.

### 8.2 Namespace information

The converter copies element local names but the current `Element` class does not store namespace URIs. The converted representation therefore does not preserve all namespace information that may be required for complete SVG, MathML, or other namespace-sensitive DOM behavior.

### 8.3 Attribute lookup

The attribute getter returns an empty string for a missing attribute. Callers cannot use that result alone to distinguish an absent attribute from an explicitly empty value.

### 8.4 Tree integrity

The ownership structure uses parent-owned children and non-owning parent pointers. However, `append_child()` does not validate every tree invariant or prevent cycles. Callers must preserve an acyclic, valid parent-child structure.

### 8.5 Text extraction

`text_content()` concatenates descendant text nodes without inserting separators. It does not apply CSS visibility or layout rules, and a direct call on a `TextNode` does not return that node's own data.

### 8.6 Element search

`find_element()` returns the first matching descendant. It excludes the receiving node itself and uses exact, case-sensitive tag-name comparison. It is not a general-purpose selector API and does not return all matches.

### 8.7 Preview truncation

Preview truncation operates on `std::string` byte length. It is not Unicode grapheme-aware and may split a multibyte character at the truncation boundary.

### 8.8 Test coverage

The passing tests demonstrate the specific cases they exercise. They should not be used as evidence for untested standards conformance, exhaustive parser behavior, or every possible DOM mutation.

## 9. Extending the implementation

When changing HTML conversion or DOM behavior, preserve the ownership boundary between Lexbor and HoneyBee.

For changes to the converter:

- Keep Lexbor-specific operations within the HTML conversion boundary.
- Ensure copied strings and attributes remain valid after the Lexbor document is destroyed.
- Consider whether namespace information or additional node types need to be represented.
- Handle allocation and parsing failures consistently.
- Add tests for the relevant node type or conversion behavior.

For changes to the DOM:

- Preserve the rule that parents own their children.
- Keep parent pointers non-owning and consistent when children are attached.
- Ensure operations preserve an acyclic, valid tree.
- Consider recursive behavior and traversal order when changing text extraction or element search.
- Add tests for empty, nested, and boundary cases.

For changes to preview behavior:

- Keep preview-specific policies separate from the underlying DOM.
- Test both default and explicitly configured truncation limits.
- Consider Unicode boundaries if truncation behavior is extended.

The existing tests provide a useful starting point for regression testing. A change should add focused tests for its new behavior rather than relying only on the existing broad cases.

## 10. Summary

HoneyBee parses HTML with Lexbor and converts the result into a project-owned DOM. The converter copies element local names, attributes, and text into HoneyBee data structures, then destroys the Lexbor document before returning.

The DOM uses `std::unique_ptr` for child ownership and non-owning parent pointers for upward navigation. Its current operations include recursive descendant-text extraction, first-match descendant element lookup, and document-title retrieval.

The ownership model assumes that callers maintain a valid, acyclic tree. The current representation also has explicit limitations, including omitted node types, absent namespace storage, and simplified attribute and text APIs.

The HTML preview component demonstrates how these facilities can be consumed independently of the parser implementation.

The focused converter, DOM, and preview test suites all passed: 24 test cases and 67 assertions. The tested implementation and test files were confirmed identical to the recorded `origin/main` revision used for comparison.

The central architectural idea is the separation between parsing and the browser's own document representation: Lexbor parses the source, while HoneyBee owns and operates on the converted tree.

## Further reading

- `src/renderer/html/convert.hpp` — HTML parsing interface and ownership contract.
- `src/renderer/html/convert.cpp` — Lexbor-to-HoneyBee conversion.
- `src/renderer/dom/node.hpp` — DOM node declarations and ownership structure.
- `src/renderer/dom/node.cpp` — DOM operations and traversal behavior.
- `src/renderer/html/preview.cpp` — A consumer of the converted DOM.
- `tests/test_convert.cpp` — HTML conversion tests.
- `tests/test_dom.cpp` — DOM behavior tests.
- `tests/test_preview.cpp` — Preview tests.
- `docs/decisions/007-dom-ownership.md` — Historical design rationale for DOM ownership.
