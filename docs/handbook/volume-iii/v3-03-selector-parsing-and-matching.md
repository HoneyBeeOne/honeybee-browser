# V3-03 — Selector Parsing and Matching

## Evidence and implementation baseline

This chapter documents selector parsing and matching as implemented in the HoneyBee Browser source tree at:

`e5877b88bb15d4649ab4f99f2d7520f2446dd7b5`

The implementation was examined in the selector parser and matcher, stylesheet rule index, cascade integration, associated tests, and relevant architectural decision records.

The focused selector test run completed successfully with 992 assertions across 242 test cases. A separate cascade and state-related run completed with 268 assertions across 80 test cases. One requested Catch2 tag, `[adr-018]`, did not match any test cases; it is not included in the successful test count as a verified test group.

This chapter describes the inspected implementation and the recorded test runs. It is not a claim of complete CSS Selectors specification conformance. Source inspection, tests present, tests executed, and standards conformance are distinct forms of evidence.

---

## 1. Introduction

A CSS selector describes which elements a style rule can affect. Selector processing therefore connects stylesheet parsing to the later stages that determine an element's style.

HoneyBee has an internal selector parser and matcher operating on its owned DOM representation. The parser converts selector text into structured objects. The matcher evaluates those structures against DOM nodes and, where required, rendering state. A selector's specificity is also calculated so that the cascade can compare matching declarations.

Selector matching is not the same operation as the cascade. Matching determines whether a rule applies to an element or pseudo-element and supplies specificity information. The cascade then considers matching declarations alongside origin, importance, source order, and other cascade rules. Those precedence rules are treated in V3-04.

This chapter covers the selector structures, supported syntax, matching algorithms, specificity, pseudo-element targets, and rule-candidate indexing. It also records implementation limitations and differences between earlier design records and current source behavior.

## 2. Selector terminology and structure

Selectors can be understood at several levels:

- A **simple selector** tests one characteristic, such as an element's type, ID, class, attribute, or pseudo-class state.
- A **compound selector** combines simple selectors that must all match the same element.
- A **complex selector** connects compounds using relationships such as descendant, child, adjacent sibling, or general sibling.
- A **selector list** contains comma-separated alternatives. An element matches the list when at least one alternative matches.

For example, the selector `article.notice > p.summary` contains two compounds. The first tests for an `article` element with class `notice`. The second tests for a `p` element with class `summary`. The child combinator requires the second element to have the first as its parent.

A selector list such as `h1, h2, .page-title` contains three alternatives. Matching any one of them is sufficient for the list to match.

These terms describe the internal matching model. They should not be taken to imply that every syntax form defined by CSS Selectors is implemented.

## 3. Internal representation

The selector implementation is declared in:

- `src/renderer/css/selectors.hpp`
- `src/renderer/css/selectors.cpp`

The main structures represent a selector as an ordered sequence of parts. Each part contains a compound selector and the combinator that relates it to the preceding part.

A compound selector contains a collection of simple selectors. The matcher requires the simple selectors in that compound to match the same element.

The implementation includes a `SimpleKind` enumeration for the supported selector categories. These include:

- Type, universal, class, ID, and attribute selectors.
- Link, visited, hover, and root pseudo-classes.
- Structural pseudo-classes such as first-child, last-child, only-child, empty, and the `nth-*` family.
- Logical pseudo-classes `:not()`, `:is()`, and `:where()`.
- The language pseudo-class `:lang()`.
- The `::before` and `::after` pseudo-element markers.

A simple selector stores additional data according to its kind. Attribute selectors, for example, retain an attribute name, match operator, and optional comparison value. The `nth-*` family stores the coefficients used by the An+B expression. Logical pseudo-classes store nested selector arguments.

The representation also defines the four relationship combinators:

- Descendant
- Child
- Adjacent sibling
- General sibling

A selector exposes parsing, matching, and specificity operations. `SelectorList` provides the corresponding list-level parsing and matching interface.

This structure is an internal representation over HoneyBee's owned DOM. It is not a Lexbor selector AST and does not delegate selector matching to Lexbor.

## 4. Parsing selector text

The principal parsing entry points are `Selector::parse()` and `SelectorList::parse()`.

The parser scans selector text and builds compounds and their relationships. Whitespace between compounds represents the descendant combinator. The explicit characters `>`, `+`, and `~` represent child, adjacent-sibling, and general-sibling relationships.

The parser recognizes simple selectors including `*`, `p`, `.notice`, `#main`, `p.notice`, and `#main.notice`.

It also recognizes supported attribute and pseudo-class forms, described in later sections.

A selector list is split into comma-separated alternatives. Empty or malformed alternatives cause parsing to fail rather than producing a valid selector list with an empty member.

The implementation uses its own identifier and delimiter scanning helpers. The inspected identifier helper accepts ASCII letters, underscore, and hyphen as initial characters, with digits additionally permitted after the first character. The inspected code does not provide the full CSS escape and Unicode identifier processing required by the CSS syntax specification.

Nested parentheses are tracked when parsing functional pseudo-classes, so commas inside a nested argument are not automatically treated as top-level selector-list separators.

An important boundary follows from this implementation: successful parsing means the input was accepted by HoneyBee's selector parser. It does not establish that the input is valid under every detail of the CSS grammar or that all browser-supported selector features are available.

## 5. Attribute selectors

The parser recognizes the seven attribute selector forms:

| Form | Meaning |
|---|---|
| `[attr]` | The attribute is present. |
| `[attr=value]` | The attribute value equals the supplied value. |
| `[attr^=value]` | The value begins with the supplied value. |
| `[attr$=value]` | The value ends with the supplied value. |
| `[attr*=value]` | The value contains the supplied value. |
| `[attr~=value]` | The value contains the supplied whitespace-separated word. |
| `[attr|=value]` | The value equals the supplied value or begins with it followed by a hyphen. |

The matcher obtains the attribute value from the element and applies the operator represented in the parsed selector.

For the word and hyphen operators, the implementation applies the corresponding token or prefix relationship rather than treating the supplied value as an arbitrary substring. Non-exact operators with an empty comparison value do not match.

The parser accepts quoted and identifier-style attribute values. The inspected quoted-value handling does not implement the full CSS string escape-processing rules.

Attribute selector matching is case-sensitive according to the direct string operations visible in this implementation. This description is about the current matcher; it should not be generalized into a claim that all HTML attribute matching is case-sensitive in every browser or for every attribute.

## 6. Combinators and DOM traversal

Combinators express relationships between the element being matched and other elements in the DOM.

### 6.1 Descendant

The descendant combinator matches when an earlier compound matches an ancestor of the current element. The matcher walks upward through the element's ancestors until it finds a matching candidate or exhausts the ancestry.

### 6.2 Child

The child combinator requires the preceding compound to match the current element's direct parent. It does not search farther up the ancestor chain.

### 6.3 Adjacent sibling

The adjacent-sibling combinator requires the preceding compound to match the immediately preceding sibling considered by the implementation.

The current implementation obtains the previous DOM sibling directly. It does not first skip non-element nodes before applying the preceding compound. Since the owned DOM can contain text nodes, whitespace between two element siblings is a relevant edge case: the immediate previous DOM node may be text rather than the preceding element.

The focused tests cover adjacent matching with consecutive element siblings. They do not establish correct handling of an intervening text node.

### 6.4 General sibling

The general-sibling combinator searches earlier siblings and succeeds if one matches the preceding compound. Unlike the adjacent-sibling operation, it can continue past earlier nodes while searching.

### 6.5 Element relationships and structural counting

The structural pseudo-class helpers count element siblings when calculating positions and same-type relationships. This is distinct from the adjacent combinator's direct previous-node traversal.

These implementation details matter when reading tests: a test using only consecutive element nodes does not exercise the same conditions as a document containing formatting whitespace represented by text nodes.


## 7. Structural pseudo-classes

The matcher implements structural pseudo-classes that inspect an element's position among its siblings or its child content.

The supported forms include:

- `:first-child`
- `:last-child`
- `:only-child`
- `:empty`
- `:first-of-type`
- `:last-of-type`
- `:only-of-type`
- `:nth-child()`
- `:nth-last-child()`
- `:nth-of-type()`
- `:nth-last-of-type()`

The positional helpers use one-based indices. The `nth-*` forms use an An+B calculation, with the implementation also recognizing `odd`, `even`, and integer-only expressions.

For an An+B expression, the matcher tests whether the element's one-based position can be represented by the expression for a non-negative integer n. The `nth-last-*` forms count from the end of the relevant sibling sequence. The `of-type` forms restrict the sibling sequence to elements with the same tag.

The `:empty` implementation checks for element children and non-whitespace text. Comments are not represented as a separate node type in the owned DOM model inspected for this chapter.

The parser's An+B handling is an implementation-specific parser, not a complete CSS tokenization and grammar implementation. In particular, the inspected conversion uses `std::stoi()` without checking that the entire numeric substring was consumed. A malformed expression with a numeric prefix followed by trailing characters may therefore be accepted. This is a source-inspection finding, not a separately executed regression test.

The structural helpers and their behavior are covered in the selector and pseudo-class test sources. Test presence should not be interpreted as proof that every boundary case in the CSS grammar is handled.

## 8. Logical pseudo-classes

HoneyBee implements three logical pseudo-classes:

- `:not()`
- `:is()`
- `:where()`

Each stores nested selector arguments. During matching, the matcher evaluates those arguments against the element:

- `:not()` matches when none of its arguments matches.
- `:is()` matches when at least one argument matches.
- `:where()` also matches when at least one argument matches.

The parser tracks nested parentheses and accepts comma-separated arguments. The current implementation calls the general selector parser for these arguments. Consequently, it accepts complex selector arguments, not only compounds.

This is an important difference from the restriction described in ADR-038. That decision record describes compound-only logical arguments and defers combinator-containing arguments. The current parser and tests show broader behavior: a logical argument containing a combinator can be parsed and evaluated. The chapter documents the inspected implementation rather than presenting the earlier ADR restriction as the current parser behavior.

This discrepancy is a documentation and design-history consideration. It does not, by itself, establish that every aspect of the current behavior conforms to the relevant CSS specification.

## 9. Language and state-dependent pseudo-classes

### 9.1 Language matching

The `:lang()` pseudo-class is supported for a simple language identifier argument.

The matcher searches the element and then its ancestors for the first non-empty `lang` attribute. It compares the requested language without regard to ASCII letter case. A match is accepted when the language tags are equal or when the element's language begins with the requested tag followed by a hyphen.

For example, a request for `en` can match `en-US`. The inspected parser accepts an identifier-style argument; it does not implement the complete CSS grammar for quoted language ranges.

### 9.2 Link and visited state

The implementation supports `:link` and `:visited` for anchor elements with a non-empty `href`.

The matcher resolves the link against the render state's base URL and checks the resulting URL against the visited-URL collection. These pseudo-classes therefore depend on rendering state as well as the element's attributes.

The presence of this internal matching behavior should not be confused with a complete browser implementation of the privacy restrictions associated with visited-link styling.

### 9.3 Hover state

The `:hover` pseudo-class uses the hovered element recorded in render state. The matcher treats the hovered element and its ancestors as matching `:hover`.

This allows ancestor selectors to respond while the pointer is over a descendant. It differs from a simple pointer-equality check against only the element stored as hovered.

Other interactive states, such as `:active` and `:focus`, are not among the pseudo-classes implemented by the inspected selector parser.


## 10. The root pseudo-class

The parser supports `:root`. The matcher treats an element as the root when its parent is absent or is the owned DOM's document node.

This is a check against the current DOM structure. It should not be read as a general implementation of every document-root or tree-scoping concept in the CSS specifications.

## 11. Specificity

HoneyBee represents selector specificity as three unsigned components: `(a, b, c)`. The components are compared lexicographically, from left to right.

The inspected implementation calculates the components using these rules:

- An ID selector increments `a`.
- A class selector, attribute selector, or ordinary supported pseudo-class increments `b`.
- A type selector or pseudo-element increments `c`.
- The universal selector contributes zero.
- `:where()` contributes zero, including the specificity of its arguments.
- `:is()` and `:not()` contribute the maximum specificity among their arguments.

For example, an ID selector has a greater first component than any number of class or type components. When the first components are equal, the second components are compared, followed by the third.

Specificity is a selector-matching result used by the cascade. It is not, by itself, the complete cascade ordering. Importance, origin, source order, and other cascade rules are treated in the following chapter.

## 12. Selector-list matching

A selector list represents comma-separated alternatives. The parser rejects empty or malformed alternatives rather than treating them as valid selectors.

When matching a selector list, the implementation evaluates its alternatives and returns the highest specificity among those that match. If no alternative matches, it returns no matching specificity.

This result lets the cascade use the specificity associated with the matching alternative. It does not mean that a selector list is expanded into independent declarations or that matching alone decides the winning declaration.

The distinction matters when reading the code: selector matching answers whether a rule applies to an element and supplies its matching specificity; the cascade later compares the resulting declarations.

## 13. Pseudo-elements

The inspected parser supports `::before` and `::after`. It also accepts the legacy single-colon spellings `:before` and `:after` as pseudo-elements.

The selector representation stores a pseudo-element marker separately from the ordinary simple-selector sequence. Matching can therefore distinguish the originating element from the requested pseudo-element target.

The cascade computes separate style maps for `::before` and `::after`. The pseudo-element tests verify parsing and the separation of these style results.

There is an important boundary between selector support and rendering support. The layout path synthesizes pseudo-element boxes after ordinary layout, but the inspected implementation only handles an empty `content` value in that path. Literal text and other content forms, such as attribute-derived or counter content, are skipped.

Pseudo-element box construction and painting belong to the layout and rendering discussion. This chapter focuses on how pseudo-elements are represented, parsed, and matched.

Unsupported pseudo-elements, including `::first-line` and `::marker`, are rejected by the inspected parser.


## 14. Rightmost-anchor rule indexing

Matching every selector in every stylesheet rule would be unnecessarily expensive. HoneyBee uses a rule index to reduce the set of rules considered for an element.

The index is based on an anchor selected from the rightmost compound selector: the compound that must match the target element itself.

The `anchor_for()` implementation chooses an anchor in this order:

1. An ID selector, if present.
2. Otherwise, a class selector, if present.
3. Otherwise, a type selector, if present.
4. Otherwise, the universal bucket.

Attribute selectors and pseudo-classes do not provide an index key in this implementation. A rightmost compound containing only those selectors is therefore placed in the universal bucket.

After stylesheet parsing, `Stylesheet::build_index()` indexes each selector alternative by its rule index. The index maintains buckets for IDs, classes, types, and universal candidates.

When candidates are requested, `candidates_for()` gathers the relevant buckets for the element's ID, classes, and tag. It then sorts and deduplicates the collected rule indices. Sorting preserves the original rule order represented by those indices; deduplication prevents a rule from being returned more than once when it is reachable through multiple buckets.

The index is an optimization, not a replacement for selector matching. An anchor only identifies a necessary condition on the target element. The complete selector may still fail because of another simple selector, an ancestor condition, a sibling relationship, or a pseudo-element target.

The implementation stores rule indices rather than independent copies of rules. The index therefore relies on the indexed rules remaining in a stable arrangement. Mutating the rules vector after building the index would require rebuilding or otherwise maintaining the index.

ADR-059 records the selector-index design. The implementation details above describe the current source and should be distinguished from the historical rationale in that decision record.

## 15. Integration with the cascade

The cascade uses the rule index to obtain candidate rules for an element. It extracts the element's ID, class tokens, and tag, then requests candidates from the applicable user-agent and author stylesheets.

Candidate selection is reused across the ordinary element pass and the `::before` and `::after` passes. Reusing the candidate set avoids repeating the same index lookup for each pseudo-element target.

Each candidate still goes through further checks. The cascade checks media conditions and calls selector-list matching with the current render state and the requested pseudo-element target. Only a successful full match produces a matching specificity for the rule.

This gives the processing path a useful separation:

1. The index narrows the possible rules using a rightmost anchor.
2. The selector matcher determines whether a candidate actually matches.
3. The matching result supplies specificity.
4. The cascade uses that result when constructing and comparing declaration candidates.

A rule appearing in the candidate set does not mean it matches. Likewise, a matching selector does not alone establish that its declaration wins. The complete precedence rules for origins, importance, specificity, and source order are the subject of V3-04.


## 16. Limitations and implementation boundaries

The selector implementation is a useful, working subset of CSS selector processing. It should not be described as a complete implementation of the CSS selector grammar or of browser matching behavior.

The following boundaries are visible in the inspected parser and matcher:

- Identifier parsing uses a restricted character model. Full CSS identifier escaping and the complete Unicode identifier rules are not implemented by the inspected helper.
- Attribute values can be quoted or identifier-like, but the inspected quoted-value path does not provide full CSS string escape processing.
- `:lang()` accepts an identifier-style argument rather than the full range of language-range syntax.
- Unknown pseudo-classes and pseudo-elements cause parsing to fail.
- The inspected implementation does not support pseudo-classes such as `:has()`, `:dir()`, `:active`, or `:focus`.
- The `:nth-child()` family does not implement the optional `of <selector-list>` clause.
- The supported pseudo-element set is limited; for example, `::first-line` and `::marker` are rejected.
- The implementation's An+B parser does not verify that `std::stoi()` consumed the complete numeric substring. This can permit malformed trailing input to be accepted.

There is also a DOM traversal boundary worth testing carefully. The adjacent-sibling combinator uses the immediately preceding DOM sibling. It does not first skip non-element nodes. The owned DOM preserves text nodes, so whitespace between two element siblings can affect this traversal. The existing adjacent-sibling tests use consecutive element siblings and do not establish behavior for intervening text nodes.

These two parser and traversal observations are source-inspection findings. They were not separately demonstrated by the test commands recorded in this chapter. They should be treated as candidates for focused regression tests, not as claims that a particular failing test was observed.

The logical-pseudo behavior also deserves careful documentation. ADR-038 describes compound-only arguments, while the current parser uses the general selector parser and accepts complex arguments. This chapter records that discrepancy without silently changing either the implementation or the historical decision record.

The distinction between unsupported, untested, and non-conforming behavior matters:

- **Unsupported** means the inspected implementation does not provide the syntax or behavior.
- **Not covered by the recorded tests** means the available test sources or executed test selection do not establish that behavior.
- **Non-conforming** requires comparison against the applicable normative specification and sufficient evidence. Source inspection alone is not enough to make that determination.

## 17. Tests and verification

### 17.1 Test sources

The repository contains selector-related tests in:

- `tests/test_selectors.cpp`
- `tests/test_pseudos.cpp`
- `tests/test_pseudo_elements.cpp`
- `tests/test_pseudo_layout.cpp`
- `tests/test_stylesheet.cpp`

The tests cover representative selector parsing and matching, attribute selectors, combinators, structural and logical pseudo-classes, specificity, selector lists, pseudo-element style separation, and stylesheet behavior.

The presence of a test in the repository establishes test coverage intent. It does not establish that the test passed in a particular build or that the implementation satisfies the complete CSS specification.

### 17.2 Build performed for this chapter

The dedicated build directory was configured with CMake using the Ninja generator and Debug configuration. The `honeybee_tests` target built successfully:

`cmake --build build-v3-03 --target honeybee_tests -j2`

The build completed with 372 of 372 steps. Compiler warnings were present; they were not addressed as part of this documentation task.

The build environment included GNU C++ 13.3.0, CMake 3.31.6, GTKMM 4.10.0, libcurl 8.5.0, Cairo 1.18.0, PangoCairo 1.52.1, librsvg 2.58.0, Lexbor 3.0.1, and Catch2 3.5.2.

### 17.3 Focused test executions

The following commands record the two focused test selections used for this chapter. They were run from the repository root after building `honeybee_tests` in `build-v3-03`.

Selector-focused selection:

`./build-v3-03/tests/honeybee_tests '[selectors],[matcher],[specificity],[logical],[pseudos],[pseudo],[pseudo-el],[stylesheet],[adr-036],[adr-038],[adr-041],[adr-059]' --reporter compact`

Cascade and state-related selection:

`./build-v3-03/tests/honeybee_tests '[cascade],[hover-sensitivity],[adr-018],[adr-026]' --reporter compact`

The selector-focused test selection was executed with the following result:

`All tests passed (992 assertions in 242 test cases)`

A separate cascade and state-related selection produced:

`All tests passed (268 assertions in 80 test cases)`

That second command also reported that no test cases matched the requested `[adr-018]` tag. The successful result therefore applies to the test cases that did match; it must not be reported as evidence that an ADR-018-specific test group ran.

These are two separate test executions. Their assertion and case counts are reported independently and should not be added together as though they represented a deduplicated inventory of tests.

### 17.4 What this verification establishes

The successful build establishes that the test target compiled and linked in the recorded environment. The focused test runs establish that the selected test cases passed in that build.

They do not establish:

- complete CSS Selectors specification conformance;
- correctness for every malformed or boundary selector input;
- correctness for every possible DOM structure;
- complete pseudo-element content rendering;
- browser interoperability;
- behavior on platforms or dependency versions not included in this verification.

A future conformance effort should add specification-derived cases, especially for escaped identifiers and strings, malformed An+B expressions, logical pseudo-class grammar, and sibling traversal in the presence of text nodes.

## 18. Source files and architectural references

### 18.1 Implementation files

The primary implementation references for this chapter are:

- `src/renderer/css/selectors.hpp` — selector data structures, selector-list interface, specificity representation, and pseudo-element targets.
- `src/renderer/css/selectors.cpp` — selector parsing, specificity calculation, and matching logic.
- `src/renderer/css/stylesheet.hpp` — stylesheet and rule-index declarations.
- `src/renderer/css/stylesheet.cpp` — rule indexing and candidate selection.
- `src/renderer/css/cascade.cpp` — candidate retrieval, full selector matching, and cascade integration.
- `src/renderer/layout/layout.cpp` — pseudo-element layout integration and generated-box handling.

### 18.2 Test files

The test sources listed in Section 17 provide the implementation-level examples and regression coverage used during this chapter's research. They should be read alongside the implementation: tests show selected expected behavior, while source inspection explains the internal path and its boundaries.

### 18.3 Architecture decision records

The following decision records provide design history and context:

- `docs/decisions/008-css-selectors.md` — selector support and selector architecture.
- `docs/decisions/018-pseudo-classes.md` — pseudo-class design history.
- `docs/decisions/026-css-variables.md` — includes historical selector context such as `:root`; its primary subject is CSS variables.
- `docs/decisions/036-attr-clear.md` — attribute-selector context; also covers the unrelated `clear` property.
- `docs/decisions/038-pseudo-expansion.md` — logical pseudo-class and pseudo expansion decisions; compare its stated argument restriction with the current parser behavior described in Section 8.
- `docs/decisions/041-pseudo-elements.md` — pseudo-element design history.
- `docs/decisions/042-absolute-positioning.md` — includes layout context relevant to generated pseudo-element boxes; its primary subject is absolute positioning.
- `docs/decisions/059-selector-index.md` — selector rule-index design.

Decision records describe decisions at particular points in the project's history. Where a record and current source differ, readers should use the evidence and revision context to understand the difference rather than assuming that the historical text automatically describes current behavior.

---

## Chapter summary

HoneyBee parses selector text into structured selector objects, matches those objects against its owned DOM and render state, calculates specificity, and uses a rightmost-anchor index to reduce the candidate rules considered by the cascade.

The index does not replace full matching, and matching does not replace cascade precedence. Pseudo-element matching is represented in the selector and cascade paths, while generated-box handling belongs to layout. The implementation supports a useful selector subset, but its parser and matcher have identifiable grammar and traversal boundaries.

The chapter's build and focused test results provide evidence for the recorded revision and environment only. They are not a claim of complete CSS conformance.

