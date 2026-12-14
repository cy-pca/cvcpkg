/* recipes/mujoco/wasm/miniz_rename.h -- MuJoCo's miniz under names of its own (wasm, wasm-mt).
 *
 * Forced into every compile of the wasm build (-include, build-wasm.sh / build-wasm.ps1): MuJoCo,
 * its dependencies and the JS bindings.  The wasm assimp bundle has miniz built into its zip.c,
 * so a program that links both (Ariadne's ariglx-web) met every mz_* / tdefl_* / tinfl_* symbol
 * twice; letting one copy win would hand the other library a miniz it was not built against.
 * Renamed, libmujoco.a calls the lib/mujoco/libminiz.a it shipped with, and nothing else.
 *
 * The list is every global symbol libminiz.a defines at deps.lock's miniz
 * (77d0dce8627735138c51770d1799a1ef48f2117d), as `llvm-nm -g --defined-only` prints them: all
 * functions, none of them a macro in miniz's own sources.  build-wasm.sh fails the build when the
 * archive defines one this header misses (a miniz update), and test.sh checks the bundle.
 */
#ifndef CVC_MUJOCO_MINIZ_RENAME_H
#define CVC_MUJOCO_MINIZ_RENAME_H
#define miniz_def_alloc_func                       cvc_mujoco_miniz_def_alloc_func
#define miniz_def_free_func                        cvc_mujoco_miniz_def_free_func
#define miniz_def_realloc_func                     cvc_mujoco_miniz_def_realloc_func
#define mz_adler32                                 cvc_mujoco_mz_adler32
#define mz_compress                                cvc_mujoco_mz_compress
#define mz_compress2                               cvc_mujoco_mz_compress2
#define mz_compressBound                           cvc_mujoco_mz_compressBound
#define mz_crc32                                   cvc_mujoco_mz_crc32
#define mz_deflate                                 cvc_mujoco_mz_deflate
#define mz_deflateBound                            cvc_mujoco_mz_deflateBound
#define mz_deflateEnd                              cvc_mujoco_mz_deflateEnd
#define mz_deflateInit                             cvc_mujoco_mz_deflateInit
#define mz_deflateInit2                            cvc_mujoco_mz_deflateInit2
#define mz_deflateReset                            cvc_mujoco_mz_deflateReset
#define mz_error                                   cvc_mujoco_mz_error
#define mz_free                                    cvc_mujoco_mz_free
#define mz_inflate                                 cvc_mujoco_mz_inflate
#define mz_inflateEnd                              cvc_mujoco_mz_inflateEnd
#define mz_inflateInit                             cvc_mujoco_mz_inflateInit
#define mz_inflateInit2                            cvc_mujoco_mz_inflateInit2
#define mz_inflateReset                            cvc_mujoco_mz_inflateReset
#define mz_uncompress                              cvc_mujoco_mz_uncompress
#define mz_uncompress2                             cvc_mujoco_mz_uncompress2
#define mz_version                                 cvc_mujoco_mz_version
#define mz_zip_add_mem_to_archive_file_in_place    cvc_mujoco_mz_zip_add_mem_to_archive_file_in_place
#define mz_zip_add_mem_to_archive_file_in_place_v2 cvc_mujoco_mz_zip_add_mem_to_archive_file_in_place_v2
#define mz_zip_clear_last_error                    cvc_mujoco_mz_zip_clear_last_error
#define mz_zip_end                                 cvc_mujoco_mz_zip_end
#define mz_zip_extract_archive_file_to_heap        cvc_mujoco_mz_zip_extract_archive_file_to_heap
#define mz_zip_extract_archive_file_to_heap_v2     cvc_mujoco_mz_zip_extract_archive_file_to_heap_v2
#define mz_zip_get_archive_file_start_offset       cvc_mujoco_mz_zip_get_archive_file_start_offset
#define mz_zip_get_archive_size                    cvc_mujoco_mz_zip_get_archive_size
#define mz_zip_get_central_dir_size                cvc_mujoco_mz_zip_get_central_dir_size
#define mz_zip_get_cfile                           cvc_mujoco_mz_zip_get_cfile
#define mz_zip_get_error_string                    cvc_mujoco_mz_zip_get_error_string
#define mz_zip_get_last_error                      cvc_mujoco_mz_zip_get_last_error
#define mz_zip_get_mode                            cvc_mujoco_mz_zip_get_mode
#define mz_zip_get_type                            cvc_mujoco_mz_zip_get_type
#define mz_zip_is_zip64                            cvc_mujoco_mz_zip_is_zip64
#define mz_zip_peek_last_error                     cvc_mujoco_mz_zip_peek_last_error
#define mz_zip_read_archive_data                   cvc_mujoco_mz_zip_read_archive_data
#define mz_zip_reader_end                          cvc_mujoco_mz_zip_reader_end
#define mz_zip_reader_extract_file_iter_new        cvc_mujoco_mz_zip_reader_extract_file_iter_new
#define mz_zip_reader_extract_file_to_callback     cvc_mujoco_mz_zip_reader_extract_file_to_callback
#define mz_zip_reader_extract_file_to_cfile        cvc_mujoco_mz_zip_reader_extract_file_to_cfile
#define mz_zip_reader_extract_file_to_file         cvc_mujoco_mz_zip_reader_extract_file_to_file
#define mz_zip_reader_extract_file_to_heap         cvc_mujoco_mz_zip_reader_extract_file_to_heap
#define mz_zip_reader_extract_file_to_mem          cvc_mujoco_mz_zip_reader_extract_file_to_mem
#define mz_zip_reader_extract_file_to_mem_no_alloc cvc_mujoco_mz_zip_reader_extract_file_to_mem_no_alloc
#define mz_zip_reader_extract_iter_free            cvc_mujoco_mz_zip_reader_extract_iter_free
#define mz_zip_reader_extract_iter_new             cvc_mujoco_mz_zip_reader_extract_iter_new
#define mz_zip_reader_extract_iter_read            cvc_mujoco_mz_zip_reader_extract_iter_read
#define mz_zip_reader_extract_to_callback          cvc_mujoco_mz_zip_reader_extract_to_callback
#define mz_zip_reader_extract_to_cfile             cvc_mujoco_mz_zip_reader_extract_to_cfile
#define mz_zip_reader_extract_to_file              cvc_mujoco_mz_zip_reader_extract_to_file
#define mz_zip_reader_extract_to_heap              cvc_mujoco_mz_zip_reader_extract_to_heap
#define mz_zip_reader_extract_to_mem               cvc_mujoco_mz_zip_reader_extract_to_mem
#define mz_zip_reader_extract_to_mem_no_alloc      cvc_mujoco_mz_zip_reader_extract_to_mem_no_alloc
#define mz_zip_reader_file_stat                    cvc_mujoco_mz_zip_reader_file_stat
#define mz_zip_reader_get_filename                 cvc_mujoco_mz_zip_reader_get_filename
#define mz_zip_reader_get_num_files                cvc_mujoco_mz_zip_reader_get_num_files
#define mz_zip_reader_init                         cvc_mujoco_mz_zip_reader_init
#define mz_zip_reader_init_cfile                   cvc_mujoco_mz_zip_reader_init_cfile
#define mz_zip_reader_init_file                    cvc_mujoco_mz_zip_reader_init_file
#define mz_zip_reader_init_file_v2                 cvc_mujoco_mz_zip_reader_init_file_v2
#define mz_zip_reader_init_mem                     cvc_mujoco_mz_zip_reader_init_mem
#define mz_zip_reader_is_file_a_directory          cvc_mujoco_mz_zip_reader_is_file_a_directory
#define mz_zip_reader_is_file_encrypted            cvc_mujoco_mz_zip_reader_is_file_encrypted
#define mz_zip_reader_is_file_supported            cvc_mujoco_mz_zip_reader_is_file_supported
#define mz_zip_reader_locate_file                  cvc_mujoco_mz_zip_reader_locate_file
#define mz_zip_reader_locate_file_v2               cvc_mujoco_mz_zip_reader_locate_file_v2
#define mz_zip_set_last_error                      cvc_mujoco_mz_zip_set_last_error
#define mz_zip_validate_archive                    cvc_mujoco_mz_zip_validate_archive
#define mz_zip_validate_file                       cvc_mujoco_mz_zip_validate_file
#define mz_zip_validate_file_archive               cvc_mujoco_mz_zip_validate_file_archive
#define mz_zip_validate_mem_archive                cvc_mujoco_mz_zip_validate_mem_archive
#define mz_zip_writer_add_cfile                    cvc_mujoco_mz_zip_writer_add_cfile
#define mz_zip_writer_add_file                     cvc_mujoco_mz_zip_writer_add_file
#define mz_zip_writer_add_from_zip_reader          cvc_mujoco_mz_zip_writer_add_from_zip_reader
#define mz_zip_writer_add_mem                      cvc_mujoco_mz_zip_writer_add_mem
#define mz_zip_writer_add_mem_ex                   cvc_mujoco_mz_zip_writer_add_mem_ex
#define mz_zip_writer_add_mem_ex_v2                cvc_mujoco_mz_zip_writer_add_mem_ex_v2
#define mz_zip_writer_add_read_buf_callback        cvc_mujoco_mz_zip_writer_add_read_buf_callback
#define mz_zip_writer_end                          cvc_mujoco_mz_zip_writer_end
#define mz_zip_writer_finalize_archive             cvc_mujoco_mz_zip_writer_finalize_archive
#define mz_zip_writer_finalize_heap_archive        cvc_mujoco_mz_zip_writer_finalize_heap_archive
#define mz_zip_writer_init                         cvc_mujoco_mz_zip_writer_init
#define mz_zip_writer_init_cfile                   cvc_mujoco_mz_zip_writer_init_cfile
#define mz_zip_writer_init_file                    cvc_mujoco_mz_zip_writer_init_file
#define mz_zip_writer_init_file_v2                 cvc_mujoco_mz_zip_writer_init_file_v2
#define mz_zip_writer_init_from_reader             cvc_mujoco_mz_zip_writer_init_from_reader
#define mz_zip_writer_init_from_reader_v2          cvc_mujoco_mz_zip_writer_init_from_reader_v2
#define mz_zip_writer_init_heap                    cvc_mujoco_mz_zip_writer_init_heap
#define mz_zip_writer_init_heap_v2                 cvc_mujoco_mz_zip_writer_init_heap_v2
#define mz_zip_writer_init_v2                      cvc_mujoco_mz_zip_writer_init_v2
#define mz_zip_zero_struct                         cvc_mujoco_mz_zip_zero_struct
#define tdefl_compress                             cvc_mujoco_tdefl_compress
#define tdefl_compress_buffer                      cvc_mujoco_tdefl_compress_buffer
#define tdefl_compress_mem_to_heap                 cvc_mujoco_tdefl_compress_mem_to_heap
#define tdefl_compress_mem_to_mem                  cvc_mujoco_tdefl_compress_mem_to_mem
#define tdefl_compress_mem_to_output               cvc_mujoco_tdefl_compress_mem_to_output
#define tdefl_compressor_alloc                     cvc_mujoco_tdefl_compressor_alloc
#define tdefl_compressor_free                      cvc_mujoco_tdefl_compressor_free
#define tdefl_create_comp_flags_from_zip_params    cvc_mujoco_tdefl_create_comp_flags_from_zip_params
#define tdefl_get_adler32                          cvc_mujoco_tdefl_get_adler32
#define tdefl_get_prev_return_status               cvc_mujoco_tdefl_get_prev_return_status
#define tdefl_init                                 cvc_mujoco_tdefl_init
#define tdefl_write_image_to_png_file_in_memory    cvc_mujoco_tdefl_write_image_to_png_file_in_memory
#define tdefl_write_image_to_png_file_in_memory_ex cvc_mujoco_tdefl_write_image_to_png_file_in_memory_ex
#define tinfl_decompress                           cvc_mujoco_tinfl_decompress
#define tinfl_decompress_mem_to_callback           cvc_mujoco_tinfl_decompress_mem_to_callback
#define tinfl_decompress_mem_to_heap               cvc_mujoco_tinfl_decompress_mem_to_heap
#define tinfl_decompress_mem_to_mem                cvc_mujoco_tinfl_decompress_mem_to_mem
#define tinfl_decompressor_alloc                   cvc_mujoco_tinfl_decompressor_alloc
#define tinfl_decompressor_free                    cvc_mujoco_tinfl_decompressor_free

#endif /* CVC_MUJOCO_MINIZ_RENAME_H */
