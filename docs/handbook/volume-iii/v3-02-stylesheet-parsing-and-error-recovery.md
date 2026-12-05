# V3-02 — Stylesheet Parsing and Error Recovery

## Evidence and implementation baseline

This chapter documents the stylesheet parser as implemented in the HoneyBee Browser source tree at:

`efb14345a07caa55b64c686b1818dc14e3f14967`

The relevant parser implementation, header, tests, and original parser decision record were compared with the current mainline baseline:

`81a1917a35d8ab82785c46a47c2a07db2e70ad54`

The relevant source files were unchanged between those revisions. The chapter therefore describes the implementation represented by the cited historical revision and confirmed against the later baseline.

This is an implementation guide, not a claim of complete CSS standards conformance. Where the implementation is narrower than the relevant CSS specification, that limitation is stated explicitly.

---

## 1. Introduction

A browser must turn stylesheet text into structured information that later rendering stages can use. In HoneyBee, this work is performed by the CSS stylesheet parser.

The parser accepts stylesheet text and constructs a `Stylesheet` object containing parsed rules and associated data. Its responsibilities include identifying rule boundaries, extracting selector and declaration text, handling selected at-rules, processing declarations, and performing additional stylesheet-level processing.

Parsing should not be confused with complete CSS validation.

A parser may retain property/value text without establishing that the property is supported by the renderer or that its value conforms to the full CSS grammar. Likewise, accepting a stylesheet does not demonstrate that every rule will affect layout or painting as a standards-compliant browser would.

This chapter focuses on the implemented parsing pipeline and its boundaries. Selector semantics, cascade behavior, inheritance, custom-property semantics, and detailed shorthand behavior are treated in their respective chapters.

## 2. The stylesheet parser model

The parser's primary entry point is:

`Stylesheet::parse(std::string_view)`

It returns a `Stylesheet` object by value. The interface does not provide a separate parse-error result describing whether the entire input was valid.

The returned object includes several important pieces of state:

- **Rules:** the parsed rule collection used by later style-processing stages.
- **Variables:** a stylesheet-level custom-property map populated during post-processing.
- **Index:** an index built from parsed rules to support later rule lookup.

A rule contains selector information and declarations. It may also carry optional media-query metadata, allowing rules extracted from supported media blocks to retain their associated condition.

The parser delegates selector-list interpretation to the selector parser. This chapter therefore describes where selector parsing enters the stylesheet pipeline, but does not attempt to explain selector grammar or matching behavior.

Similarly, the presence of a declaration in the resulting data structure does not by itself establish that the renderer supports or consumes it.

## 3. The parsing pipeline and rule boundaries

At a high level, stylesheet parsing proceeds through these stages:

1. Receive stylesheet text.
2. Remove comments.
3. Scan the resulting text for ordinary rules and supported at-rules.
4. Parse selectors and declaration blocks for eligible rules.
5. Process individual declaration candidates.
6. Perform stylesheet-level custom-property extraction and variable resolution.
7. Build the rule index.
8. Return the resulting `Stylesheet`.

These stages are not a complete implementation of the CSS Syntax parsing algorithm. They describe the organization of the current HoneyBee implementation.

### 3.1 Comment removal

The parser has a comment-stripping stage that removes CSS-style block comments delimited by `/*` and `*/`.

The implementation does not track whether a comment-like sequence occurs inside a quoted string. Consequently, comment removal should not be assumed to reproduce all the string-aware behavior required by a complete CSS tokenizer.

This is an important limitation when interpreting unusual or malformed input.

### 3.2 Ordinary rule scanning

For an ordinary style rule, the parser identifies a selector portion and a corresponding declaration block.

The rule-scanning implementation uses brace depth when locating the end of a rule. This provides basic handling of nested braces, but it is not a complete tokenizer: the scanning logic is not fully aware of quoted-string boundaries.

Once the selector portion and declaration block have been identified, selector parsing is delegated to `SelectorList::parse`.

Rules with invalid or empty selector information are skipped rather than being added as ordinary usable style rules.

The details of selector-list grammar, compound selectors, combinators, and matching are covered in V3-03.

### 3.3 At-rules

The implementation has dedicated handling for selected at-rules rather than treating every at-rule identically.

**`@media`**

The parser recognizes supported media conditions and extracts the rules contained in the block, associating the resulting rules with media-query metadata.

The precise media-query evaluation model belongs to V3-07.

**`@supports`**

The parser evaluates supported feature queries and extracts the contained rules when the condition is accepted.

This is an implementation-specific supported subset, not evidence that the complete CSS Conditional Rules specification is implemented.

**`@import` and other at-rules**

The general at-rule skipping path handles constructs such as `@import` and other at-rules that do not have a dedicated parsing path in this implementation.

A skipped at-rule is not equivalent to an imported stylesheet being fetched and parsed.

**Nested at-rules**

The implementation has specific behavior for some nesting combinations. A nested `@supports` block inside `@media` is parsed while propagating the outer media condition to the extracted rules.

Other nested at-rules inside `@media`, including nested `@media` and `@import`, are skipped. Nested at-rules inside `@supports`, including nested `@supports` and `@media`, are also skipped.

These behaviors should not be generalized into support for arbitrary nested CSS at-rules.

## 4. Comments and whitespace

Whitespace is skipped or trimmed at several points in the parsing process. This helps the parser identify rule boundaries and normalize candidate declaration text.

Comment removal occurs before the later rule and declaration processing stages.

These operations are practical preprocessing steps, but they do not amount to a complete CSS tokenizer. In particular, the limitations of quote handling and escape processing remain relevant when interpreting malformed or unusual stylesheet input.

The parser's behavior should therefore be described in terms of its implemented scanning rules rather than as a guarantee that all CSS comments, strings, and whitespace combinations are interpreted according to the full CSS Syntax specification.

## 5. Declaration-block parsing

After an eligible rule has been identified, its declaration block is divided into candidate declarations.

The `split_declarations` routine scans the declaration-block text and uses semicolons to identify candidate boundaries.

A semicolon terminates a candidate when it is outside a tracked quoted string and the combined nesting depth for parentheses and square brackets is zero.

The implementation tracks:

- Single-quoted strings.
- Double-quoted strings.
- A combined nesting-depth counter for parentheses and square brackets.

This is a limited scanning mechanism. It does not maintain separate matching-delimiter stacks, and it does not validate that opening and closing delimiters are correctly paired. The shared depth counter is therefore a boundary-tracking heuristic, not a delimiter validation mechanism.

It also does not implement CSS escape-sequence handling when interpreting quoted strings. An escaped quote is therefore not guaranteed to receive the treatment required by a complete CSS tokenizer.

The result is a sequence of candidate declaration strings. Each candidate is processed separately by the declaration-processing stage.

This separation is important: finding candidate boundaries does not establish that the candidates are valid CSS declarations.

## 6. Declaration processing and `!important`

Each candidate declaration is passed through declaration-processing logic.

The implementation broadly performs the following operations:

1. Trim surrounding whitespace.
2. Locate the first colon separating property text from value text.
3. Reject candidates without a separator.
4. Reject candidates with an empty property or value.
5. Detect and remove a recognized trailing `!important` marker.
6. Pass the remaining property and value to shorthand expansion.
7. Store the resulting declaration or declarations.

The first-colon split is a practical parsing rule. It should not be mistaken for full validation of a property's value grammar.

### 6.1 Property names and values

The declaration-processing stage does not perform complete CSS property-identifier grammar validation.

For ordinary properties, nonempty property and value text can be retained as property/value data. This includes the possibility that a property is unknown or unsupported by the renderer.

Therefore:

- A retained declaration is not necessarily a supported CSS property.
- A nonempty value is not necessarily valid according to the property's formal grammar.
- A declaration being stored does not prove that later rendering stages consume it.

Recognized shorthand properties receive additional processing, so their behavior differs from ordinary property/value retention.

### 6.2 `!important`

The parser recognizes a trailing `!important` marker during declaration processing and records the corresponding importance state in the resulting declaration data.

This chapter describes recognition and extraction at the parsing boundary. The effect of importance on cascade ordering belongs to V3-04.

### 6.3 Shorthand expansion boundary

After basic declaration processing, the implementation calls `expand_shorthand`.

Recognized shorthand handling includes properties and groups such as:

- `margin` and `padding`.
- `border` and side-specific border shorthands.
- `background`.
- `flex` and `flex-flow`.
- `grid-template`.
- `border-width`.

A shorthand declaration may produce multiple stored declarations rather than exactly one declaration corresponding to the original input.

Some recognized shorthand forms may be dropped when the implementation cannot expand them. In particular, the current `background` shorthand handling is restricted to color-only forms; URL, gradient, and multi-layer forms are dropped. Other recognized shorthand forms may also be discarded when their implementation-specific expansion rejects the input.

This differs from the ordinary-property path, where property/value text is generally retained without full grammar validation. Recognition of a shorthand does not imply support for its complete CSS grammar.

Detailed shorthand expansion behavior is outside this chapter's scope and is covered in V3-09.

## 7. Post-processing: custom properties and rule indexing

Parsing does not end when the individual rules and declarations have been collected.

After rule parsing, `Stylesheet::parse` performs additional stylesheet-level processing.

### 7.1 Custom-property extraction

The implementation scans parsed rules for custom-property declarations in rules whose selector list contains an exact `:root` selector, then uses the eligible declarations to populate the stylesheet-level `Stylesheet::variables` map.

This is a stylesheet-global mechanism: the collected values are not stored as computed custom properties on individual elements.

It should not be interpreted as evidence of the element-scoped computed custom-property model described by ADR-083. ADR-083 records an accepted design direction, but its implementation and validation were deferred at the documented baseline.

The detailed custom-property design, current behavior, and limitations belong in V3-06.

### 7.2 Variable resolution

The parser resolves both whole-value and embedded `var()` occurrences in ordinary declarations using the stylesheet-level variable data. This describes the implementation's current stylesheet-level preprocessing behavior; it should not be read as an implementation of the complete CSS computed-value-time custom-property model.

When a referenced variable is undefined, a supplied fallback is used when available. Otherwise, the containing declaration is removed. A stored variable value that itself contains `var()` is not recursively resolved by this pass: the fallback is used if present; otherwise, the declaration is removed. Custom-property declarations themselves are excluded from this ordinary-declaration resolution pass.

This means that the declaration collection returned by `Stylesheet::parse` may differ from the declarations initially extracted from the source text.

The operation is part of the parser's post-processing behavior, not merely a later rendering-stage lookup.

This chapter records that boundary without attempting to explain the full semantics of custom-property inheritance or computed values. Those subjects require the dedicated V3-06 treatment.

### 7.3 Rule indexing

After the additional declaration processing, the implementation builds the stylesheet's rule index.

The index uses the rightmost simple selector as an anchor and stores rule indices in ID, class, type, and universal buckets. It is part of the returned `Stylesheet` state and supports subsequent candidate-rule lookup while retaining rule indices rather than pointers.

The index is built after parsing. Mutating the stylesheet's rule collection afterward can make the stored indices stale.

The indexing operation should not be confused with selector matching itself. The selector model and the way matching participates in style calculation are covered in V3-03 and later chapters.

## 8. Malformed input and error recovery

The parser contains several practical mechanisms for handling malformed input.

Examples include:

- Skipping rules whose selector information is invalid or empty.
- Ignoring declaration candidates without a usable property/value separator.
- Rejecting candidates with empty property or value text.
- Skipping certain malformed or unsupported at-rule structures.
- Continuing to process other candidates after an individual declaration is rejected.
- Stopping the parse loop when an ordinary rule's declaration block is unterminated; later rules are not guaranteed to be recovered.

Malformed declarations can be bypassed while processing continues within the same rule, and stray closing braces can be skipped. An unterminated rule is different: it stops the parse loop.

However, this is limited recovery behavior. It should not be described as complete CSS Syntax error recovery or as a guarantee that every malformed construct is handled according to browser interoperability requirements.

The parser API returns a `Stylesheet` object without a separate parse-error result. That interface fact does not imply that parsing cannot encounter exceptional conditions, nor does it mean that all input has been accepted or interpreted successfully.

The original parser decision record, ADR-009, provides historical design context. Where its design intentions differ from the current implementation, the implementation source is the authority for this chapter's description.

## 9. Parser limitations

The current parser has several boundaries that contributors should keep in mind.

### 9.1 It is not a complete CSS tokenizer

Comment removal and rule scanning do not consistently track quoted-string state. Declaration splitting has limited quote and nesting tracking and does not process CSS escapes as a complete tokenizer would.

### 9.2 It does not validate every property grammar

Ordinary property/value text can be retained without full property-specific validation. Retention does not establish renderer support or standards validity.

### 9.3 At-rule support is selective

The parser has dedicated paths for `@media` and `@supports`, while other at-rules may be skipped. Nested at-rule support is limited to explicitly handled cases.

### 9.4 Recovery is implementation-specific

Malformed selectors, declarations, rules, and at-rules are handled through local rejection or skipping mechanisms. These do not establish complete standards-defined error recovery.

### 9.5 Parsing includes post-processing

The output of the parser reflects more than syntactic extraction. Custom-property extraction, `var()` resolution, removal of declarations with unresolved references, and rule indexing also affect the returned stylesheet state.

### 9.6 Parsing is not rendering

A parsed rule or retained declaration does not prove that it matches an element, wins the cascade, affects computed style, or changes layout and painting.

Those are separate stages of the browser's rendering pipeline.

## 10. Tests, verified behavior, and summary

The stylesheet test source includes coverage for areas such as:

- Empty stylesheet input.
- Ordinary style rules.
- Selector lists and malformed selectors.
- Stray closing braces and unterminated rules.
- Comment stripping.
- At-rule handling.
- Declaration parsing.
- Malformed declaration candidates.
- `!important` handling.

The existence of these tests establishes that test cases have been written for those areas. It does not, by itself, establish that the tests were executed successfully at the historical source revision, that all relevant edge cases are covered, or that the implementation conforms to the corresponding CSS specifications.

Three kinds of evidence must remain distinct:

1. **Tests present:** the repository contains test cases for a behavior.
2. **Tests executed:** a recorded test run demonstrates that those cases were run and reports their result.
3. **Standards conformance:** appropriate conformance evidence demonstrates behavior against the relevant specification requirements.

One category must not be substituted for another.

### Summary

HoneyBee's stylesheet parser converts stylesheet text into a structured `Stylesheet` containing rules, declarations, stylesheet-level variables, and a rule index.

Its implementation includes ordinary rule scanning, selected at-rule handling, declaration splitting, basic declaration processing, shorthand expansion, custom-property post-processing, variable resolution, and rule indexing.

It also has meaningful limitations: scanning is not a complete CSS tokenizer, property grammar validation is incomplete, at-rule support is selective, and malformed-input recovery is implementation-specific.

Understanding these boundaries is essential when modifying the parser or interpreting its output. Later chapters build on this foundation to explain selector parsing and matching, cascade behavior, inheritance, custom properties, and other parts of the rendering pipeline.

---

## Further reading

- **ADR-009 — CSS Parser:** historical design context for the stylesheet parser.
- **V3-03 — Selector Parsing and Matching:** selector-list parsing and matching behavior.
- **V3-04 — Specificity, Cascade, and Origins:** how declarations participate in cascade decisions.
- **V3-06 — Custom Properties and `var()`:** stylesheet custom-property behavior and the ADR-083 design direction.
- **V3-07 — Media and Supports Rules:** media-query representation and evaluation.
- **V3-09 — Shorthand Expansion and Property Support:** detailed shorthand processing behavior.

## Source baseline

The implementation claims in this chapter are pinned to:

`efb14345a07caa55b64c686b1818dc14e3f14967`

The relevant parser header, implementation, tests, and ADR-009 were compared against:

`81a1917a35d8ab82785c46a47c2a07db2e70ad54`

No changes to those relevant source files were found in that comparison.
