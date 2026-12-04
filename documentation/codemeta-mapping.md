# Using Codemeta to feed the NumPEx Software Catalog

![Static Badge](https://img.shields.io/badge/Status-Draft-orange?style=for-the-badge)

**NumPEx Software Catalog** is a living list of software projects adhering to the [NumPEx software integration guidelines](https://numpex-pc5.gitlabpages.inria.fr/tutorials/projects/guidelines/index.html).

This document provides recommendations for creating a [CodeMeta](https://codemeta.github.io/) file which can be used to automatically import your project into the NumPEx Software Catalog. It defines conventions for structuring CodeMeta files so that they contain all the information required by the catalog, in a uniform and consistent manner across projects.

Some NumPEx catalog fields can be populated directly from existing CodeMeta properties, while others, for which no direct CodeMeta property exists, are described using custom `numpex-catalog` properties:

<<<<<<< HEAD
> [!TIP]
> Our [Codemeta creator](https://numpex.github.io/codemeta-creator/) tool can be used to easily generate Codemeta files adhering to the present convention from a webform.

## Requirements on Codemeta file
=======
- `numpex-catalog:annotatedLink`, used to associate URLs with a specific role. Each entry is a structured object containing:
  - `url`: the link to the resource
  - `roleName`: a controlled vocabulary value indicating the type of resource (e.g., `numpex-catalog:guix_package`)
- `numpex-catalog:contributions`, used to associate software with NumPEx projects and, optionally, their workpackages.

Following these conventions ensures that metadata for NumPEx projects is both human-readable and machine-actionable, while maintaining a consistent and uniform structure of CodeMeta files. Standard CodeMeta tools can still validate and process the properties they recognize, and the NumPEx catalog importer can interpret the custom properties to populate the corresponding catalog fields automatically.

> [!TIP]
> Our [CodeMeta creator](https://numpex.github.io/codemeta-creator/) tool can be used to easily generate CodeMeta files adhering to the present convention from a webform.

## Requirements on CodeMeta file
>>>>>>> 7b7bb87 (Update doc)

### 1. Context

- The `@context` property of the CodeMeta file **shall** include:
  1. the standard CodeMeta context: `"https://w3id.org/codemeta/3.0"` or `"https://doi.org/10.5063/schema/codemeta-2.0"` depending on the selected CodeMeta version,
  2. the `numpex-catalog` namespace required to identify the custom NumPEx vocabulary,
  3. the definition of the `Role`, `roleName` and `url` terms, required to describe [annotated links](#4-annotated-links),
  4. the definition of the `project` and `workpackages` terms, required to describe [software contributions](#5-software-contributions).

An example of complete context would therefore look like this:

```json
"@context": [
  "https://doi.org/10.5063/schema/codemeta-2.0",
  {
    "numpex-catalog": "https://numpex.github.io/sw-catalog/terms-1.0/index.jsonld#",
    "Role": "https://schema.org/Role",
    "roleName": "https://schema.org/roleName",
    "url": "https://schema.org/url",
    "project": "numpex-catalog:project",
    "workpackages": "numpex-catalog:workpackages"
  }
]
```

### 2. Type

- The `@type` property of the CodeMeta file **shall** be set to either `"SoftwareSourceCode"` or `"SoftwareApplication"`.

### 3. Description

- The `description` property of the CodeMeta file **shall** provide a textual description of the project:

  | ParentType | Property | Type | Description |
  |---|---|---|---|
  | schema:Thing | description | Text | A description of the item. |

### 4. Annotated Links

- The CodeMeta file **may** include a custom `numpex-catalog:annotatedLink` property.
- When present, this property **shall** contain an array of `Role` objects, each including the following properties:
  - `roleName` — specifying the type of resource,
  - `url` — specifying the full URL of the resource.

- The following additional requirements apply to the `numpex-catalog:annotatedLink` property:

  | Role | Requirement | Example |
  |---|---|---|
  | **Documentation** | If project documentation exists, the `annotatedLink` property **shall** include a `Role` object with `roleName` `"numpex-catalog:documentation"`. The `url` **shall** point to the project documentation. | `json { "@type": "Role", "roleName": "numpex-catalog:documentation", "url": "https://example.com/supercomputesim/docs" }` |
  | **Discussion** | If a project discussion forum or mailing list exists, the `annotatedLink` property **shall** include a `Role` object with `roleName` `"numpex-catalog:discussion"`. The `url` **shall** point to the forum or mailing list. | `json { "@type": "Role", "roleName": "numpex-catalog:discussion", "url": "https://forum.example.com/supercomputesim" }` |
  | **Guix Package** | If a Guix package exists, the `annotatedLink` property **shall** include a `Role` object with `roleName` `"numpex-catalog:guix_package"`. The `url` **shall** point to the Guix package recipe. | `json { "@type": "Role", "roleName": "numpex-catalog:guix_package", "url": "https://guix.example.com/supercomputesim.scm" }` |
  | **Spack Package** | If a Spack package exists, the `annotatedLink` property **shall** include a `Role` object with `roleName` `"numpex-catalog:spack_package"`. The `url` **shall** point to the Spack package recipe. | `json { "@type": "Role", "roleName": "numpex-catalog:spack_package", "url": "https://spack.example.com/supercomputesim.py" }` |

- For maximum interoperability, the CodeMeta file **may** also include a `relatedLink` property (part of standard CodeMeta schema) duplicating some or all of the URLs listed in the `annotatedLink` property. Standard CodeMeta tools will look into the `relatedLink` property[^1], while the NumPEx Software Catalog importer uses the `numpex-catalog:annotatedLink` property.

### 5. Software Contributions

- The CodeMeta file **may** include a custom `numpex-catalog:contributions` property.
- This property describes the association between a software and the NumPEx projects to which it contributes. This association is reciprocal: NumPEx projects contribute to software development, and software contributes to the research work carried out within those projects.
- When present, this property **shall** contain an array of objects. Each object describes one NumPEx project and may optionally specify the associated workpackages.

Each contribution object shall contain the following property:

- `project` — the canonical identifier of a NumPEx project, as defined in the central NumPEx project reference list. The identifier is case-insensitive: the catalog importer always convert it to lowercase before lookup.

It may also contain:

- `workpackages` — an array of positive integers identifying the workpackages within that NumPEx project. If this property is absent, the association applies to the project as a whole, without identifying specific workpackages.

For example:

```json
"numpex-catalog:contributions": [
  {
    "project": "exa-dost",
    "workpackages": [2, 3]
  },
  {
    "project": "exa-di",
    "workpackages": [1]
  },
  {
    "project": "exa-ma"
  }
]
```

In this example, the software is associated with three NumPEx projects. For `exa-dost`, the contribution concerns workpackages 2 and 3; for `exa-di`, it concerns workpackage 1; and for `exa-ma`, no specific workpackage is identified.

The values used for `project` **shall** be canonical project identifiers from the NumPEx project reference list. Project names or aliases should not be used in their place. Workpackage numbers are interpreted in the context of their associated project.

No contribution role or direction is specified at this stage. The property only records the association between the software and the relevant NumPEx projects and workpackages.

## A minimal CodeMeta file example

```json
{
  "@context": [
    "https://doi.org/10.5063/schema/codemeta-2.0",
    {
      "numpex-catalog": "https://numpex.github.io/sw-catalog/terms-1.0/index.jsonld#",
      "Role": "https://schema.org/Role",
      "roleName": "https://schema.org/roleName",
      "url": "https://schema.org/url",
      "project": "numpex-catalog:project",
      "workpackages": "numpex-catalog:workpackages"
    }
  ],

  "@type": "SoftwareSourceCode",
  "name": "SuperComputeSim",
  "description": "A high-performance simulation toolkit for supercomputers.",
  "version": "2.3.1",
  "license": "https://spdx.org/licenses/MIT",
  "programmingLanguage": "C++",
  "author": {
    "@type": "Person",
    "name": "Alice Dupont",
    "affiliation": {
      "@type": "Organization",
      "name": "National HPC Lab"
    }
  },
  "codeRepository": "https://gitlab.com/hpc/supercomputesim",
  "numpex-catalog:annotatedLink": [
    {
      "@type": "Role",
      "roleName": "numpex-catalog:documentation",
      "url": "https://example.com/supercomputesim/docs"
    },
    {
      "@type": "Role",
      "roleName": "numpex-catalog:discussion",
      "url": "https://forum.example.com/supercomputesim"
    },
    {
      "@type": "Role",
      "roleName": "numpex-catalog:guix_package",
      "url": "https://guix.example.com/supercomputesim.scm"
    },
    {
      "@type": "Role",
      "roleName": "numpex-catalog:spack_package",
      "url": "https://spack.example.com/supercomputesim.py"
    }
  ],
  "numpex-catalog:contributions": [
    {
      "project": "exa-dost",
      "workpackages": [2, 3]
    },
    {
      "project": "exa-di",
      "workpackages": [1]
    }
  ]
}
```

The two snippets specifically added for the NumPEx catalog are:

- The additional definitions in `@context`.
- The `numpex-catalog:annotatedLink` and `numpex-catalog:contributions` properties.

## Consolidated Mapping

The following table presents the overall resulting mapping from CodeMeta file to NumPEx catalog properties, using the [Jq](https://jqlang.org) query syntax:

| NumPEx Catalog | JQ query to extract the information from CodeMeta file |
|---|---|
| _Name_ | `.name` |
| _Description_ | `.description` |
| _Documentation_ | `."numpex-catalog:annotatedLink"[] \| select(.roleName == "numpex-catalog:documentation") \| .url` |
| _Discussion_ | `."numpex-catalog:annotatedLink"[] \| select(.roleName == "numpex-catalog:discussion") \| .url` |
| _Guix Package_ | `."numpex-catalog:annotatedLink"[] \| select(.roleName == "numpex-catalog:guix_package") \| .url` |
| _Spack Package_ | `."numpex-catalog:annotatedLink"[] \| select(.roleName == "numpex-catalog:spack_package") \| .url` |
| _NumPEx Contributions_ | `."numpex-catalog:contributions"[]` |

[^1]: However, due to the lack of semantics associated with the individual URLs, we can hardly imagine any useful processing of the `relatedLink` property, except presenting all the links "in bulk" to the user. That was the main reason for introducing annotated links.
